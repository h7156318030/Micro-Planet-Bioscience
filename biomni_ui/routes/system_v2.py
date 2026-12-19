"""Modular v0.2.1+ system, truth-matrix, M0-M10 telemetry, and runtime diagnostics routes."""

from __future__ import annotations

import os
import platform
from typing import Any

from fastapi import APIRouter

router = APIRouter()


@router.get("/api/tools/health-summary")
def tools_health_summary():
    """Exact usable vs quarantined count for Biomni specialist tools (Zero-Facade Policy)."""
    from biomni_ui.tools import biomni_tools

    return biomni_tools.health_summary()


@router.get("/api/system/truth-matrix")
def system_truth_matrix():
    """Live machine-verified status of every major subsystem (no hardcoded claims)."""
    from biomni_ui.connect import app_store
    from biomni_ui.core import http_cache, tool_cache
    from biomni_ui.store import optional_packages
    from biomni_ui.tools import biomni_tools, fast_connectors, mcp_client

    bt = biomni_tools.health_summary()
    enabled_mcp = mcp_client.enabled_servers()
    opt = optional_packages.listing()
    packs_ready = sum(1 for p in opt.get("packs", []) if p.get("installed"))
    packs_total = len(opt.get("packs", []))
    cli_auto = [c for c in opt.get("cli", []) if c.get("auto_url")]
    cli_found = sum(1 for c in opt.get("cli", []) if c.get("found"))
    store_items = app_store.catalog()["entries"]
    workers_env = int(os.getenv("BIOMNI_UI_WORKERS", "0") or 0)

    return {
        "platform": platform.system(),
        "elastic_workers_default": workers_env,
        "biomni_tools": {
            "usable": bt["usable"],
            "quarantined": bt["quarantined"],
            "total": bt["total"],
            "usable_pct": bt["usable_pct"],
        },
        "fast_connectors": {
            "count": len(fast_connectors.REGISTRY),
            "http_cache_entries": http_cache.cache_stats()["entries"],
            "tool_cache_entries": tool_cache.cache_stats()["entries"],
        },
        "mcp": {
            "catalog_total": len(store_items),
            "zero_auth_available": sum(1 for e in store_items if e.get("auth") == "none"),
            "connected_enabled": len(enabled_mcp),
        },
        "packages": {
            "packs_ready": packs_ready,
            "packs_total": packs_total,
            "cli_found": cli_found,
            "cli_one_click_supported": len(cli_auto),
            "bootstrap": opt.get("bootstrap"),
        },
    }


@router.get("/api/system/runtime-info")
def system_runtime_info():
    """Lightweight CPU, RAM, and worker-pool telemetry."""
    info: dict[str, Any] = {
        "platform": f"{platform.system()} {platform.release()}",
        "python": platform.python_version(),
        "elastic_workers_configured": int(os.getenv("BIOMNI_UI_WORKERS", "0") or 0),
        "cpu_count": os.cpu_count() or 1,
    }
    try:
        import psutil

        vm = psutil.virtual_memory()
        info["ram_total_gb"] = round(vm.total / (1024**3), 1)
        info["ram_used_pct"] = round(vm.percent, 1)
        info["cpu_pct"] = round(psutil.cpu_percent(interval=0.05), 1)
    except Exception:
        pass
    return info
