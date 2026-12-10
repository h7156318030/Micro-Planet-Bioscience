---
title: Read and summarise a Word, PowerPoint, Excel or PDF file
description: Read a document the user attached, in parts if it is long, and give a structured summary with the key facts, dates and numbers, and what is missing
category: Office
when_to_use: The user gives a document, deck, sheet or PDF and asks for a summary, the key points, the obligations or dates in it, a comparison of two versions, or a translation
avoid: Legal advice on a contract. For a contract, list the terms and dates and say that a lawyer should review them. For writing a new document, use the matching office skill
uses: biomni_ui.office.read_office
chain: Upstream: the file the user attached. Downstream: a meeting note, report or plan can use the summary
---
## How to do it
1. **Read the whole file in parts.** Call `read_office(path)`. If the reply ends with "call again with start=N", call again with `start=N` until you have read everything. Long files: keep a note of each part.
2. **Identify the document:** type, author or issuer, date, version, and the stated purpose.
3. **Write the summary in this order:** conclusion or purpose (one or two sentences); key facts with their numbers, dates and names, each tied to a section or slide or page; decisions, obligations or next steps in the text; what the document does not say that the user might expect.
4. **For a contract:** list parties, term and renewal, payment amounts and dates, termination, liability limits, governing law and any clause that needs attention. Say that this is not legal advice.
5. **For a deck:** one line per slide (its message), then the sources it cites.
6. **For a spreadsheet:** the sheets, what each holds, the totals, and any formula whose value is missing.
7. **For a translation:** keep the structure (headings, table rows, numbering). Put the result in `make_docx` when the user wants a file.
8. Quote at most one short phrase from the source. Do not invent content the file does not contain.
