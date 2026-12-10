"""The adapted film's own mark: a dotted planet with a ring, drawn from one list of dots so that the particle animation (which gathers dots into the logo) and the logo it hands over to
(an SVG of the same dots) agree. Nothing of the original brand is kept: no logo, no name, no address."""

from __future__ import annotations

import math

PRODUCT = "Micro-Planet Bioscience"
INK = "#1e1c17"
ACCENT = "#2b6b5a"


def dots() -> list[dict[str, float]]:
    """About 110 dots in a square of -0.5..0.5: a planet (a disc of dots, denser to the middle) and a tilted ring of larger dots around it. Deterministic."""
    out: list[dict[str, float]] = []
    golden = math.pi * (3 - math.sqrt(5))
    n = 70
    for i in range(n):
        r = 0.27 * math.sqrt((i + 0.5) / n)
        a = i * golden
        out.append({"x": round(r * math.cos(a), 6), "y": round(r * math.sin(a), 6), "radius": round(0.0105 + 0.004 * (1 - r / 0.27), 6)})
    tilt = math.radians(-24)
    m = 44
    for j in range(m):
        t = 2 * math.pi * j / m
        ex, ey = 0.47 * math.cos(t), 0.14 * math.sin(t)
        x = ex * math.cos(tilt) - ey * math.sin(tilt)
        y = ex * math.sin(tilt) + ey * math.cos(tilt)
        out.append({"x": round(x, 6), "y": round(y, 6), "radius": 0.0085})
    return out


def _circles(size: float, ox: float, oy: float, colour: str) -> str:
    return "".join(f'<circle cx="{ox + (d["x"] + 0.5) * size:.2f}" cy="{oy + (d["y"] + 0.5) * size:.2f}" r="{d["radius"] * size * 1.9:.2f}" fill="{colour}"/>' for d in dots())


def symbol_svg() -> str:
    """The mark alone (the size of the original symbol: 150 x 149)."""
    return f'<svg width="151" height="149" viewBox="0 0 151 149" fill="none" xmlns="http://www.w3.org/2000/svg">{_circles(148, 1.5, 0.5, ACCENT)}</svg>'


def lockup_svg() -> str:
    """The mark and the name side by side (the size of the original lockup: 1003 x 149). The name is set to a fixed width so that it does not depend on the fonts of the computer."""
    return (f'<svg width="1003" height="149" viewBox="0 0 1003 149" fill="none" xmlns="http://www.w3.org/2000/svg">{_circles(148, 0.5, 0.5, ACCENT)}'
            f'<text x="176" y="96" font-family="Segoe UI, Inter, Arial, sans-serif" font-size="78" font-weight="600" fill="{INK}" textLength="805" lengthAdjust="spacingAndGlyphs">{PRODUCT}</text></svg>')


def blank_svg() -> str:
    """Where the original showed its company's logo: nothing (the same size, so that the layout does not move)."""
    return '<svg width="1239" height="300" viewBox="0 0 1239 300" fill="none" xmlns="http://www.w3.org/2000/svg"></svg>'


def dots_js() -> str:
    """The dots as the JavaScript array literal the original's panels hold."""
    body = ",\n".join(f"    {{ x: {d['x']}, y: {d['y']}, radius: {d['radius']} }}" for d in dots())
    return f"[\n{body}\n  ]"
