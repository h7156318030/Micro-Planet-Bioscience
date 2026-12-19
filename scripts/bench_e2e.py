"""End-to-end micro-benchmark for v0.2.1 M3: progressive router token savings & cache speed."""

from __future__ import annotations

import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from biomni_ui.core import http_cache
from biomni_ui.skills import skill_router
from biomni_ui.tools import fast_connectors


def main() -> None:
    full_doc = fast_connectors.render_connector_skill_doc(list(fast_connectors.REGISTRY.keys()))
    queries = [
        "Find TP53 pathogenic variants in ClinVar and UniProt structure",
        "检索 KRAS G12C 临床试验与 ChEMBL 小分子抑制剂",
        "Run pathway enrichment on RNA-seq DEGs",
    ]
    routed_lens = []
    for q in queries:
        r = skill_router.render_routed_context(q)
        routed_lens.append(len(r["prompt_snippet"]))
        print(f"QUERY={q!r} -> connectors={r['connectors']} chars={len(r['prompt_snippet'])}")
    avg_routed = sum(routed_lens) / len(routed_lens)
    reduction = (1.0 - avg_routed / max(1, len(full_doc))) * 100.0
    print(f"FULL_DOC_CHARS={len(full_doc)} AVG_ROUTED_CHARS={avg_routed:.1f} REDUCTION={reduction:.1f}%")

    # Cache hit latency check
    http_cache.put_cached("bench:m3", "https://example.invalid/bench", 200, "application/json", b'{"ok":true,"ts":1}', ttl_seconds=60)
    t0 = time.perf_counter()
    for _ in range(100):
        _ = http_cache.get_cached("bench:m3")
    avg_ms = (time.perf_counter() - t0) * 1000.0 / 100.0
    print(f"SQLITE_CACHE_GET_AVG_MS={avg_ms:.3f}")


if __name__ == "__main__":
    main()
