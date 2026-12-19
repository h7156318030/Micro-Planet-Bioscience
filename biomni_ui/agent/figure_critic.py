"""Publication Figure-Critic Loop (M6): deterministic + optional VLM visual QA.

Inspects generated PNG/figure files for common publication defects (tiny resolution,
extreme aspect ratio, blank/uniform canvas, tiny file size) and optionally runs a
configured vision-language model (`vlm_fn`) with bounded 2-round repair guidance.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Callable

MAX_REPAIR_ROUNDS = 2


def inspect_figure(
    image_path: str | Path,
    *,
    vlm_fn: Callable[[Path, str], str] | None = None,
    round_num: int = 1,
) -> dict[str, Any]:
    """Audit one generated figure and return issues, pass flag, and repair prompt."""
    p = Path(image_path)
    issues: list[str] = []
    meta: dict[str, Any] = {"path": str(p), "round": round_num, "exists": p.is_file()}

    if not p.is_file():
        return {
            "passed": False,
            "issues": ["Figure file does not exist."],
            "meta": meta,
            "repair_prompt": f"Regenerate the missing figure at {p.name}.",
            "can_retry": round_num < MAX_REPAIR_ROUNDS,
        }

    size_bytes = p.stat().st_size
    meta["size_bytes"] = size_bytes
    if size_bytes < 1024:
        issues.append(f"Figure file is suspiciously small ({size_bytes} bytes).")

    # Deterministic pixel/geometry audit via Pillow (if installed)
    try:
        from PIL import Image, ImageStat

        with Image.open(p) as im:
            w, h = im.size
            meta["width"] = w
            meta["height"] = h
            meta["mode"] = im.mode
            if w < 400 or h < 300:
                issues.append(f"Resolution too low for publication ({w}x{h}; minimum recommended 400x300).")
            ratio = max(w / max(1, h), h / max(1, w))
            if ratio > 4.2:
                issues.append(f"Extreme aspect ratio ({ratio:.2f}:1) may clip labels or shrink text.")
            rgb = im.convert("RGB")
            stat = ImageStat.Stat(rgb)
            if max(stat.stddev) < 2.0:
                issues.append("Canvas appears blank or nearly uniform (low pixel variance).")
    except ImportError:
        meta["pil_available"] = False
    except Exception as e:
        issues.append(f"Could not decode image: {type(e).__name__}: {e}")

    vlm_notes = ""
    if vlm_fn is not None and not any("decode" in i for i in issues):
        try:
            vlm_notes = (vlm_fn(p, "Audit for overlapping labels, clipped axes, missing legend, or unreadable font.") or "").strip()
            if vlm_notes and any(k in vlm_notes.lower() for k in ("overlap", "clipped", "unreadable", "missing legend", "truncated")):
                issues.append(f"VLM visual audit flagged: {vlm_notes[:240]}")
        except Exception as e:
            meta["vlm_error"] = f"{type(e).__name__}: {e}"

    passed = len(issues) == 0
    repair_prompt = ""
    if not passed:
        repair_prompt = (
            "Please fix the following figure defects and re-export at 300 DPI with tight_layout()/bbox_inches='tight':\n"
            + "\n".join(f"- {i}" for i in issues)
        )
    return {
        "passed": passed,
        "issues": issues,
        "meta": meta,
        "vlm_notes": vlm_notes,
        "repair_prompt": repair_prompt,
        "can_retry": (not passed) and round_num < MAX_REPAIR_ROUNDS,
    }
