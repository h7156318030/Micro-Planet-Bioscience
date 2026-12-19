"""Lightweight runtime performance & prompt-cache telemetry for the harness."""

from __future__ import annotations

import threading
import time
from typing import Any

_LOCK = threading.Lock()
_STATE: dict[str, Any] = {
    "started_at": time.time(),
    "llm_calls": 0,
    "ttft_samples_ms": [],
    "input_tokens": 0,
    "cache_read_tokens": 0,
    "cache_creation_tokens": 0,
    "warm_kernel_hits": 0,
    "cold_kernel_boots": 0,
    "rg_searches": 0,
    "python_searches": 0,
    "mpb_parallel_calls": 0,
    "mpb_parallel_tasks": 0,
    "compactions": 0,
    "deterministic_compactions": 0,
    "compaction_tokens_saved": 0,
    "startup_ms": None,
    "http_cache_hits": 0,
    "http_cache_misses": 0,
    "http_bytes_saved": 0,
    "tool_cache_hits": 0,
    "tool_cache_misses": 0,
    "tool_bytes_saved": 0,
    "tool_cache_hits_by_source": {},
    "parallel_tool_batches": 0,
}
_MAX_SAMPLES = 100


def record_llm(
    *,
    ttft_ms: float | None = None,
    input_tokens: int | None = None,
    cache_read_tokens: int | None = None,
    cache_creation_tokens: int | None = None,
) -> None:
    with _LOCK:
        _STATE["llm_calls"] += 1
        if ttft_ms is not None and ttft_ms >= 0:
            samples = _STATE["ttft_samples_ms"]
            samples.append(round(float(ttft_ms), 1))
            if len(samples) > _MAX_SAMPLES:
                del samples[:-_MAX_SAMPLES]
        if input_tokens:
            _STATE["input_tokens"] += int(input_tokens)
        if cache_read_tokens:
            _STATE["cache_read_tokens"] += int(cache_read_tokens)
        if cache_creation_tokens:
            _STATE["cache_creation_tokens"] += int(cache_creation_tokens)


def record_kernel(*, warm_hit: bool) -> None:
    with _LOCK:
        if warm_hit:
            _STATE["warm_kernel_hits"] += 1
        else:
            _STATE["cold_kernel_boots"] += 1


def record_search(*, used_rg: bool) -> None:
    with _LOCK:
        if used_rg:
            _STATE["rg_searches"] += 1
        else:
            _STATE["python_searches"] += 1


def record_parallel(task_count: int) -> None:
    with _LOCK:
        _STATE["mpb_parallel_calls"] += 1
        _STATE["mpb_parallel_tasks"] += max(0, int(task_count))


def record_compaction(*, tokens_saved: int = 0, deterministic: bool = False) -> None:
    with _LOCK:
        _STATE["compactions"] += 1
        if deterministic:
            _STATE["deterministic_compactions"] += 1
        if tokens_saved > 0:
            _STATE["compaction_tokens_saved"] += int(tokens_saved)


def set_startup_ms(ms: float) -> None:
    with _LOCK:
        _STATE["startup_ms"] = round(float(ms), 1)


def record_http_cache(*, hit: bool, saved_bytes: int = 0) -> None:
    with _LOCK:
        if hit:
            _STATE["http_cache_hits"] += 1
            if saved_bytes > 0:
                _STATE["http_bytes_saved"] += int(saved_bytes)
        else:
            _STATE["http_cache_misses"] += 1


def record_tool_cache(*, source: str, hit: bool, saved_bytes: int = 0) -> None:
    with _LOCK:
        if hit:
            _STATE["tool_cache_hits"] += 1
            if saved_bytes > 0:
                _STATE["tool_bytes_saved"] += int(saved_bytes)
            by_src = _STATE["tool_cache_hits_by_source"]
            by_src[source] = int(by_src.get(source, 0)) + 1
        else:
            _STATE["tool_cache_misses"] += 1


def record_parallel_batch(count: int) -> None:
    with _LOCK:
        _STATE["parallel_tool_batches"] += 1
        _STATE["mpb_parallel_tasks"] += max(0, int(count))


def snapshot() -> dict[str, Any]:
    from biomni_ui.core import fast_json, http_cache, tool_cache
    from biomni_ui.agent import file_tools, execution_port
    from biomni_ui.store import optional_packages
    from biomni_ui.tools import fast_connectors
    from biomni_ui.papers import screening

    hc = http_cache.cache_stats()
    tc = tool_cache.cache_stats()
    ext_ports = [p for p in execution_port.list_execution_ports() if p["kind"] == "external_cli" and p["available"]]

    with _LOCK:
        samples = list(_STATE["ttft_samples_ms"])
        avg_ttft = round(sum(samples) / len(samples), 1) if samples else None
        total_in = _STATE["input_tokens"] + _STATE["cache_read_tokens"]
        cache_hit_pct = round(100.0 * _STATE["cache_read_tokens"] / total_in, 1) if total_in > 0 else 0.0
        warm_total = _STATE["warm_kernel_hits"] + _STATE["cold_kernel_boots"]
        warm_hit_pct = round(100.0 * _STATE["warm_kernel_hits"] / warm_total, 1) if warm_total > 0 else 0.0
        http_total = _STATE["http_cache_hits"] + _STATE["http_cache_misses"]
        http_hit_pct = round(100.0 * _STATE["http_cache_hits"] / http_total, 1) if http_total > 0 else 0.0
        tool_total = _STATE["tool_cache_hits"] + _STATE["tool_cache_misses"]
        tool_hit_pct = round(100.0 * _STATE["tool_cache_hits"] / tool_total, 1) if tool_total > 0 else 0.0
        return {
            "llm_calls": _STATE["llm_calls"],
            "avg_ttft_ms": avg_ttft,
            "input_tokens": _STATE["input_tokens"],
            "cache_read_tokens": _STATE["cache_read_tokens"],
            "cache_creation_tokens": _STATE["cache_creation_tokens"],
            "cache_hit_pct": cache_hit_pct,
            "warm_kernel_hits": _STATE["warm_kernel_hits"],
            "cold_kernel_boots": _STATE["cold_kernel_boots"],
            "warm_kernel_hit_pct": warm_hit_pct,
            "rg_searches": _STATE["rg_searches"],
            "python_searches": _STATE["python_searches"],
            "mpb_parallel_calls": _STATE["mpb_parallel_calls"],
            "mpb_parallel_tasks": _STATE["mpb_parallel_tasks"],
            "compactions": _STATE["compactions"],
            "deterministic_compactions": _STATE["deterministic_compactions"],
            "compaction_tokens_saved": _STATE["compaction_tokens_saved"],
            "startup_ms": _STATE["startup_ms"],
            "http_cache_hits": _STATE["http_cache_hits"],
            "http_cache_misses": _STATE["http_cache_misses"],
            "http_cache_hit_pct": http_hit_pct,
            "http_bytes_saved": _STATE["http_bytes_saved"],
            "http_cache_entries": hc["entries"],
            "tool_cache_hits": _STATE["tool_cache_hits"],
            "tool_cache_misses": _STATE["tool_cache_misses"],
            "tool_cache_hit_pct": tool_hit_pct,
            "tool_bytes_saved": _STATE["tool_bytes_saved"],
            "tool_cache_entries": tc["entries"],
            "tool_cache_by_source": tc["by_source"],
            "parallel_tool_batches": _STATE["parallel_tool_batches"],
            "fast_connectors_count": len(fast_connectors.REGISTRY),
            "external_harnesses_available": [p["id"] for p in ext_ports],
            "engines": {
                "json": fast_json.BACKEND,
                "ripgrep": bool(getattr(file_tools, "rg_path", lambda: None)()),
                "uv": bool(getattr(optional_packages, "uv_path", lambda: None)()),
                "code_mode_sdk": True,
                "prompt_caching": True,
                "http_pooling": True,
                "auto_compaction": True,
                "lazy_startup": True,
                "http_ttl_cache": True,
                "exa_search": True,
                "fast_connectors": True,
                "kernel_guards": True,
                "admission_freeze": True,
                "jev_classifier": screening.detect_jev_provider() is not None,
            },
        }
