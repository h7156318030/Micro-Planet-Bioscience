"""Cold-start import benchmark for Micro-Planet Bioscience backend."""

from __future__ import annotations

import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ["BIOMNI_DISABLE_AUTO_UPDATE"] = "1"
os.environ["BIOMNI_DISABLE_BG_PACKS"] = "1"


def measure() -> dict[str, float]:
    t0 = time.perf_counter()
    import biomni_ui.server  # noqa: F401

    total_ms = (time.perf_counter() - t0) * 1000.0
    print(f"TOTAL_SERVER_IMPORT_MS={total_ms:.1f}")
    return {"total_ms": round(total_ms, 1)}


if __name__ == "__main__":
    measure()
