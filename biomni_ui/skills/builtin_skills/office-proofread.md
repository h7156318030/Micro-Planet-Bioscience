---
title: Proofread a document for consistency and errors
description: Check a Word, PowerPoint or Excel document for wrong totals, conflicting dates and names, broken numbering and unsupported claims, and list each issue with a suggested fix
category: Office
when_to_use: The user asks to check, proofread, review or verify a document before it is sent or presented
avoid: Rewriting the whole document (only if the user asks). Judging the science or the law behind the content: say what needs an expert
uses: biomni_ui.office.read_office
chain: Upstream: the document the user attached. Downstream: the user makes the fixes, or asks for a corrected copy with make_docx
---
## How to do it
1. **Read the whole document** with `read_office` (in parts if it is long).
2. **Check these, in order:**
   - numbers: totals equal the sum of their parts; percentages add up where they should; the same figure is the same everywhere;
   - dates: each date is possible; events are in order; a deadline is not before the date it depends on;
   - names and terms: spelled the same way throughout; the same product or project has one name;
   - structure: heading and figure or table numbers in order; every "see Figure 3" points to something that exists;
   - claims: a claim with a number has a source; a source is named in the text or the source list.
3. **Report in a table:** `where | issue | suggested fix`. Quote the exact words, and give the section, slide, sheet and cell where you can.
4. **Mark your confidence:** "certain" for arithmetic and typing errors; "check" for anything that needs the author's intent.
5. **Do not change the file** unless the user asks. If they do, make a corrected copy with make_docx and keep the original wording wherever it is not in error.
6. Reply with the count of issues by type and the most serious one first.
