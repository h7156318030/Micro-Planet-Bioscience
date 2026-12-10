"""P2-4: recompute the statistics an answer reports and say where they do not agree with each other.

No data is needed: a reported result carries its own checks. A ratio with its 95% confidence interval implies a p-value; a t, F or
chi-square statistic with its degrees of freedom implies a p-value; an estimate has to lie inside its own interval. The numbers are
recomputed here with scipy, compared with what the answer says, and a difference larger than rounding explains is reported.

What it can and cannot tell, plainly:
- It finds numbers that do not agree with each other (a typo, a copied value, a p-value from another model). It cannot tell whether the
  analysis behind the numbers was the right one, or whether the data produced them.
- Only the common written forms are read: "HR = 0.71 (95% CI 0.47-1.06), p = 0.09", "t(24) = 2.31, p = 0.03", "F(2, 57) = 4.1, p = 0.02",
  "chi2(3) = 7.8, p = 0.05". A result written in another way is not checked, and the report does not say it was fine.
- Rounding is allowed for: the recomputed p-value is taken over the range the rounded inputs allow, and the reported p over the range its
  digits allow. A ratio and interval give a p-value only to about the second digit, so those are compared more loosely.
"""

from __future__ import annotations

import math
import re
from typing import Any

_NUM = r"\d*\.?\d+(?:[eE][-+]?\d+)?"
_P = rf"p\s*(?P<op>[=<>≤≥])\s*(?P<p>{_NUM})"
_RATIO = re.compile(
    rf"(?P<name>HR|OR|RR|IRR|hazard ratio|odds ratio|risk ratio|rate ratio)[^0-9\n]{{0,12}}(?P<est>{_NUM})\s*[\(\[]\s*(?:95\s*%?\s*CI\s*[:,=]?\s*)?"
    rf"(?P<lo>{_NUM})\s*(?:-|–|—|to|,|;)\s*(?P<hi>{_NUM})(?P<tail>[^\n]{{0,90}})", re.IGNORECASE)  # the p-value may stand inside the bracket or after it
_T = re.compile(rf"\bt\s*\(\s*(?P<df>{_NUM})\s*\)\s*=\s*(?P<stat>-?{_NUM})\s*[,;]?\s*{_P}", re.IGNORECASE)
_F = re.compile(rf"\bF\s*\(\s*(?P<df1>{_NUM})\s*,\s*(?P<df2>{_NUM})\s*\)\s*=\s*(?P<stat>{_NUM})\s*[,;]?\s*{_P}")
_CHI = re.compile(rf"(?:χ\s*[2²]|chi[- ]?(?:square|squared)?\s*2?|X\s*2)\s*\(\s*(?P<df>{_NUM})\s*(?:,\s*N\s*=\s*\d+)?\s*\)\s*=\s*(?P<stat>{_NUM})\s*[,;]?\s*{_P}", re.IGNORECASE)
_SIGNIF = 0.05


def _decimals(text: str) -> int:
    m = re.match(r"\d*\.(\d+)", text)
    return len(m.group(1)) if m else 0


def _p_range(reported: str, op: str) -> tuple[float, float]:
    """The values a reported p could stand for: '= 0.03' is 0.025 to 0.035; '< 0.001' is anything below."""
    value = float(reported)
    half = 0.5 * 10 ** -_decimals(reported)
    if op == "=":
        return max(value - half, 0.0), value + half
    if op in ("<", "≤"):
        return 0.0, value
    return value, 1.0


def _finding(kind: str, quote: str, reported: str, recomputed: tuple[float, float], consistent: bool, note: str) -> dict[str, Any]:
    low, high = recomputed
    return {"kind": kind, "quote": " ".join(quote.split())[:160], "reported": reported, "recomputed": f"{low:.4g}" if abs(low - high) < 1e-12 else f"{low:.4g} to {high:.4g}",
            "consistent": consistent, "note": note}


def _compare(kind: str, quote: str, op: str, reported: str, interval: tuple[float, float], slack: float = 1.0) -> dict[str, Any]:
    """The reported p against the p-values the inputs allow. `slack` widens the recomputed range (a ratio and its interval give p loosely)."""
    lo, hi = interval
    lo, hi = lo / slack, min(hi * slack, 1.0)
    r_lo, r_hi = _p_range(reported, op)
    overlaps = lo <= r_hi and r_lo <= hi
    shown = f"p {op} {reported}"
    if overlaps:
        return _finding(kind, quote, shown, interval, True, "")
    side_reported = r_hi < _SIGNIF or (op == "=" and float(reported) < _SIGNIF)
    side_recomputed = hi < _SIGNIF
    flips = (side_reported != side_recomputed) and not (lo < _SIGNIF <= hi)
    note = "the recomputed p-value is on the other side of 0.05" if flips else "the recomputed p-value differs more than rounding explains"
    return _finding(kind, quote, shown, interval, False, note)


def _norm_sf(z: float) -> float:
    return 0.5 * math.erfc(z / math.sqrt(2))


def _ratio_p(est: float, lo: float, hi: float) -> tuple[float, float]:
    """The two-sided p-value of a ratio from its 95% interval (normal on the log scale), over the range the rounding of the inputs allows."""
    def p(e: float, l: float, h: float) -> float:
        se = (math.log(h) - math.log(l)) / (2 * 1.959964)
        return 2 * _norm_sf(abs(math.log(e)) / se) if se > 0 else 1.0

    cands = []
    for de in (-1, 0, 1):
        for dl in (-1, 0, 1):
            for dh in (-1, 0, 1):
                step = lambda v: 0.5 * 10 ** -_decimals(f"{v}")  # noqa: E731
                e, l, h = est + de * step(est), lo + dl * step(lo), hi + dh * step(hi)
                if e > 0 and 0 < l < h:
                    cands.append(p(e, l, h))
    return (min(cands), max(cands)) if cands else (p(est, lo, hi), p(est, lo, hi))


def check(text: str) -> list[dict[str, Any]]:
    """Every statistic in the text that could be recomputed, as findings (consistent or not). A statistic in a form not read is not listed."""
    from scipy import stats

    found: list[dict[str, Any]] = []
    for m in _RATIO.finditer(text):
        est, lo, hi = float(m["est"]), float(m["lo"]), float(m["hi"])
        quote = m.group(0)
        if lo <= 0 or hi <= 0 or est <= 0:
            continue
        if not lo <= est <= hi:
            found.append(_finding("ratio", quote, f"{m['name']} {m['est']} ({m['lo']}-{m['hi']})", (est, est), False, "the estimate lies outside its own confidence interval"))
            continue
        centre = (math.log(lo) + math.log(hi)) / 2
        width = math.log(hi) - math.log(lo)
        if abs(math.log(est) - centre) > 0.05 + 0.05 * width:
            found.append(_finding("ratio", quote, f"{m['name']} {m['est']} ({m['lo']}-{m['hi']})", (est, est), False,
                                  "the estimate is not at the centre of its confidence interval on the log scale"))
            continue
        pm = re.search(_P, m["tail"] or "", re.IGNORECASE)
        if pm:
            found.append(_compare("ratio", quote, pm["op"], pm["p"], _ratio_p(est, lo, hi), slack=1.35))
    for m in _T.finditer(text):
        df, stat = float(m["df"]), abs(float(m["stat"]))
        step = 0.5 * 10 ** -_decimals(m["stat"].lstrip("-"))
        p_hi, p_lo = 2 * stats.t.sf(max(stat - step, 0), df), 2 * stats.t.sf(stat + step, df)
        found.append(_compare("t-test", m.group(0), m["op"], m["p"], (p_lo, min(p_hi, 1.0))))
    for m in _F.finditer(text):
        step = 0.5 * 10 ** -_decimals(m["stat"])
        stat = float(m["stat"])
        found.append(_compare("F-test", m.group(0), m["op"], m["p"], (stats.f.sf(stat + step, float(m["df1"]), float(m["df2"])), stats.f.sf(max(stat - step, 0), float(m["df1"]), float(m["df2"])))))
    for m in _CHI.finditer(text):
        step = 0.5 * 10 ** -_decimals(m["stat"])
        stat = float(m["stat"])
        found.append(_compare("chi-square", m.group(0), m["op"], m["p"], (stats.chi2.sf(stat + step, float(m["df"])), stats.chi2.sf(max(stat - step, 0), float(m["df"])))))
    return found


def problems(findings: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [f for f in findings if not f["consistent"]]
