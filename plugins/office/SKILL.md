---
title: Office documents: choose the right file type and make it
description: Word, Excel, PDF, PowerPoint, calendar and table files: which tool makes which file, how to edit an existing one, and how to pull data out of a PDF
category: Office
when_to_use: The user asks for a document, a spreadsheet, a PDF, slides, a calendar file, a table converted or taken out of a PDF, or an existing Word file to be continued or converted
avoid: Do not send, upload or email any file (the app never does that for you). Do not overwrite a file the user gave you: every tool here writes a new file
uses: make_docx, fill_docx, make_pdf, make_xlsx, read_office, make_ics (base office tools), make_deck (biomni_ui.report), pdf_merge, pdf_pages, pdf_tables, pdf_to_images, convert_table, convert_document, docx_append (the office plugin)
chain: A finished table can go into make_docx as a table, into make_xlsx as a sheet with a chart, or into make_deck as a slide table
---
## Choose the file
| The user wants | Use |
|---|---|
| A report, plan, memo or minutes that will be edited | `make_docx` (`style='gov'` for a Chinese official layout) |
| A fixed document that must not change | `make_pdf` |
| Numbers that will be sorted, summed or charted | `make_xlsx` (formulas start with '='; a chart per sheet) |
| Slides that will be edited | `make_deck`, then `render_deck` to check the pages |
| A talk as a video | `make_video` (see the video guide, `video-guide`) |
| A calendar entry or deadline | `make_ics` |
| A form or letter filled from a template | `fill_docx` (a copy; {{name}} placeholders) |
| Sections added to a Word file the user already has | `docx_append` (a copy; the original is kept) |
| A Markdown draft turned into Word, or Word turned into Markdown | `convert_document` (needs Pandoc on this computer) |
| Some pages of a PDF, several PDFs joined | `pdf_pages`, `pdf_merge` |
| Pages of a PDF as pictures (a figure, or to look at a page) | `pdf_to_images` |
| The tables inside a PDF (a paper, a supplement) | `pdf_tables` (one Excel sheet per table) |
| A CSV, TSV, Excel or JSON table in another format | `convert_table` |
| Read any of these files | `read_office` |

## Steps
1. Read the input first with `read_office` (or `pdf_tables` for a PDF table). Say what was read; if the file is a scan, no text is found and you must say so.
2. Build the file with one tool call per file. Give each section a heading and keep the sources in a line of its own.
3. For a PDF table, check a few cells against the page image (`pdf_to_images`) before the numbers are used. Table extraction can split or merge cells.
4. For a file that exists already, use the copy tools (`docx_append`, `fill_docx`, `convert_table`); never write over the original.
5. Report the file names. The Results panel shows them, so the user can open them.

## Quality bar
- A number in a document or a workbook must come from a tool output or the user's file. Say where it came from.
- Text in a table cell stays text: a value that starts with '=' is shown as written, unless it is meant as a formula in make_xlsx.
- Chinese text works in every tool here; check that a Chinese file name is kept.
- If Pandoc or LibreOffice is missing, the reply says so and offers the tool that does not need it.
