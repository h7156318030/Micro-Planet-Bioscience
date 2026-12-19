"""Optional zero-overhead offline dev harness for Stanford Biomni-Eval1.

NOT imported by the main desktop app and NOT bundled into any installer.
Run manually when benchmarking model/prompt accuracy changes:
    python scripts/eval_biomni_eval1.py --help
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path


def score_exact_match(predictions: list[dict[str, str]], gold: list[dict[str, str]]) -> dict[str, float]:
    gold_map = {str(g["id"]): str(g["answer"]).strip().lower() for g in gold}
    total = len(gold_map)
    correct = sum(1 for p in predictions if str(p.get("answer", "")).strip().lower() == gold_map.get(str(p.get("id")), ""))
    return {"total": total, "correct": correct, "accuracy": round(correct / max(1, total), 4)}


def main() -> None:
    ap = argparse.ArgumentParser(description="Optional offline Biomni-Eval1 scorer")
    ap.add_argument("--predictions", type=Path, help="JSON list of {id, answer}")
    ap.add_argument("--gold", type=Path, help="JSON list of {id, answer}")
    args = ap.parse_args()
    if not args.predictions or not args.gold:
        print("Optional offline dev script ready. Pass --predictions and --gold JSON files to score.")
        return
    preds = json.loads(args.predictions.read_text(encoding="utf-8"))
    gold = json.loads(args.gold.read_text(encoding="utf-8"))
    print(json.dumps(score_exact_match(preds, gold), indent=2))


if __name__ == "__main__":
    main()
