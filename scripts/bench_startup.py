"""Cold-start import benchmark for Micro-Planet Bioscience backend."""

from __future__ import annotations

import os
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ["BIOMNI_DISABLE_AUTO_UPDATE"] = "1"
os.environ["BIOMNI_DISABLE_BG_PACKS"] = "1"
os.environ.setdefault("BIOMNI_UI_NO_BACKGROUND", "1")


def _measure_bare_fastapi_ms() -> float:
    code = "import time; t0 = time.perf_counter(); import fastapi; print((time.perf_counter() - t0) * 1000.0)"
    proc = subprocess.run(
        [sys.executable, "-c", code],
        capture_output=True,
        text=True,
        timeout=30,
        check=True,
    )
    return float(proc.stdout.strip().splitlines()[-1])


def measure() -> dict[str, float | list[str]]:
    t0 = time.perf_counter()
    import biomni_ui.server  # noqa: F401

    total_ms = (time.perf_counter() - t0) * 1000.0
    eager = [m for m in ("langchain", "langchain_core", "requests", "httpx", "rich") if m in sys.modules]
    bare_fastapi_ms = _measure_bare_fastapi_ms()
    own_overhead_ms = max(0.0, total_ms - bare_fastapi_ms)

    print(f"BARE_FASTAPI_MS={bare_fastapi_ms:.1f}")
    print(f"TOTAL_SERVER_IMPORT_MS={total_ms:.1f}")
    print(f"SERVER_OWN_OVERHEAD_MS={own_overhead_ms:.1f}")
    print(f"EAGER_HEAVY_IMPORTS={','.join(eager) if eager else 'none'}")
    return {
        "bare_fastapi_ms": round(bare_fastapi_ms, 1),
        "total_ms": round(total_ms, 1),
        "own_overhead_ms": round(own_overhead_ms, 1),
        "eager_heavy_imports": eager,
    }


if __name__ == "__main__":
    measure()
