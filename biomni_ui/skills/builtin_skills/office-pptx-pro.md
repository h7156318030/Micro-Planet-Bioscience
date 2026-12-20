---
title: Executive and scientific PowerPoint presentation builder (.pptx)
description: Build and refine polished PowerPoint (.pptx) research decks with python-pptx, consistent 16:9 typography, high-DPI embedded plots, clean visual hierarchy, and layout overlap verification
category: Office
when_to_use: Generating lab meeting decks, journal club slides, biotech investor/pipeline presentations, or editing existing .pptx slide templates
avoid: Crowding slides with walls of text, using low-resolution stretched images, or overlapping text boxes and chart labels
uses: python, python-pptx, matplotlib
---
# Scientific & Executive PowerPoint (.pptx) Workflow

## Key Rules

1. **Slide Discipline**: Use 16:9 widescreen (`13.333 x 7.5 in`), clear action-oriented slide titles (takeaway first), max 3–5 concise bullets per text zone, and ample whitespace.
2. **High-DPI Visuals**: Render charts at 300 DPI matching the slide palette and aspect ratio before inserting via `slide.shapes.add_picture(...)` so nothing stretches or blurs.
3. **Template Preservation**: When updating an existing `.pptx`, work on a copy and preserve existing slide masters, theme colors, fonts, and logos.
4. **Post-Build Verification**: Re-open the `.pptx` with `python-pptx`, verify slide count, confirm zero empty placeholder boxes remain, and check bounding boxes for text/shape overlaps.
