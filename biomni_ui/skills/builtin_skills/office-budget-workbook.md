---
title: Budget, tracker or data summary in Excel
description: Build an Excel workbook with live formulas: an itemised budget or tracker, totals that recalculate, number formats and a chart
category: Office
when_to_use: The user asks for a budget, cost estimate, expense sheet, tracker, schedule of items or a summary table in Excel or as a spreadsheet
avoid: Analysis of a large dataset with statistics (use the analysis tools and make_chart); a single table inside a report (put it in make_docx's table)
uses: biomni_ui.office.make_xlsx, biomni_ui.office.read_office
chain: Upstream: the items, quantities and prices from the user, or a file read with read_office. Downstream: the workbook for the user; a proposal can refer to its totals
---
## How to do it
1. **Get the inputs.** Items, quantities, unit prices, dates and owners come from the user or from a file. Never invent a price. Leave an unknown value empty and flag it in a note column with "to confirm".
2. **Put the arithmetic in formulas, not in typed numbers.** Each row's amount is a formula, for example `=B2*C2`. Use `make_xlsx` with `total: True` so the SUM row is also a formula.
3. **Sheets:** one sheet for the detail (the items), one for the summary if the user wants totals by category. Give each sheet a short name.
4. **Formats:** amounts `#,##0.00`; percentages `0.0%`; dates `yyyy-mm-dd`. Set `formats` per header.
5. **Chart only when it helps** (a split of cost by category): add `chart` with `kind`, `category` and `values`.
6. **Build:** `make_xlsx([{ "name": ..., "header": [...], "rows": [...], "formats": {...}, "total": True }], filename)`. Cells must be typed values or formulas; do not write numbers as text.
7. **Check:** read the file back with `read_office`. The totals must equal the sum of the rows. Formulas show as text there until Excel or WPS calculates them, so check the numbers you computed in code as well.
8. Reply with the file name, the total, and the items still marked "to confirm".
