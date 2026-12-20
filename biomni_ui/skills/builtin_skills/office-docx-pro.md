---
title: Professional Word document authoring and OOXML-safe revision (.docx)
description: Create, edit, and validate complex Word (.docx) manuscripts and reports using python-docx and minimal OOXML edits while preserving existing styles, tables, figures, comments, and tracked changes
category: Office
when_to_use: Creating or modifying structured Word (.docx) manuscripts, grant proposals, SOPs, or formal reports where layout fidelity and existing formatting must be preserved
avoid: Overwriting original files in place, stripping comments/tracked changes, or delivering unverified documents without checking structure and rendering
uses: python, python-docx, read_file
---
# Professional Word (.docx) Workflow

## Key Rules

1. **Non-Destructive Work**: Always work on a copy (`output_*.docx`) and never overwrite the user's original source file.
2. **Preserve Structure**: When editing an existing `.docx`, inspect paragraphs, tables, styles, headers/footers, and comments first; apply minimal targeted edits instead of rebuilding from plain text.
3. **Publication Formatting**: Use consistent heading hierarchy (`Heading 1–3`), clean tables with repeating header rows, crisp 300 DPI embedded figures with captions, and proper page margins.
4. **Verification Before Delivery**: Re-open the saved `.docx` with `python-docx` to verify paragraph count, table dimensions, non-empty text, and zip XML integrity before presenting it to the user.
