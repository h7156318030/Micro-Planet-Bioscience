---
title: Publication-grade multi-panel figure composer (Nature / Cell / Science)
description: Compose publication-grade multi-panel biomedical figures with journal typography, colorblind-safe Okabe-Ito palettes, clean axes, exact statistical annotations, and 300 DPI layout discipline
category: Reports
when_to_use: Creating publication-ready charts, multi-panel figures, volcano plots, survival curves, or composite scientific figures for manuscripts, slides, or reports
avoid: Using rainbow/jet colormaps, tiny overlapping labels, or raster canvases larger than 4000x4000 px
uses: python, matplotlib, seaborn
---

# Publication-Grade Multi-Panel Figure Composer

Use this workflow whenever generating charts or composite figures for manuscripts, slides, or reports.

## Visual Standards
1. **Canvas & DPI**: Keep single-column width at `3.5 in` (89 mm) and double-column width at `7.2 in` (183 mm), `dpi=300` (never exceed 4000×4000 px).
2. **Typography**: Sans-serif (`Arial` / `Helvetica` / `DejaVu Sans`), panel labels bold uppercase (`A`, `B`, `C`, 10–12 pt), axis titles 8–9 pt, tick labels 7–8 pt. Zero overlapping text.
3. **Colorblind-Safe Palette**: Default to Okabe-Ito (`#0072B2`, `#E69F00`, `#009E73`, `#D55E00`, `#CC79A7`, `#56B4E9`, `#000000`) or perceptually uniform colormaps (`viridis`, `cividis`, `RdBu_r` centered at 0 for log2FC/z-scores). Never use rainbow/jet.
4. **Axes & Clutter**: Remove top and right spines (`ax.spines[['top','right']].set_visible(False)`), keep tick marks outward, include exact sample sizes (`n=...`) and exact test + FDR/q-value on every comparison.
5. **Output**: Save both vector (`SVG`/`PDF`) and `PNG` at 300 DPI in the workspace results folder and verify visual cleanliness before presenting.
