---
title: Weekly or daily report as a Word document
description: Write a weekly or daily work report in Word: what was done, what is in progress, next week's plan, and the risks and decisions needed
category: Office
when_to_use: The user asks for a weekly report, daily report, progress update or status note, or wants notes from the week turned into a report for a manager or team
avoid: Formal government documents (use office-gov-document) and research reports with charts (use report-with-charts)
uses: biomni_ui.office.make_docx, biomni_ui.office.read_office
chain: Upstream: the user's notes, pasted items, or files read with read_office. Downstream: the .docx is for the user to send; the app does not send it
---
## How to do it
1. **Collect the facts first.** Use only what the user gave: notes, pasted items, or files read with `read_office`. Do not invent tasks, numbers or dates. If an owner or date is missing, write "to confirm" against that item.
2. **Group by outcome, not by day.** Use four sections: done this week (with the result), in progress (with the next milestone), next week (owner and date for each item), and risks and decisions needed (what, the effect, what is needed).
3. **Put the conclusion first.** One summary sentence, for example "3 of 4 milestones met; the data request is blocked by IT".
4. **Build the file with one call:** `make_docx(title, sections, filename, subtitle="date · name", summary=...)`. Use lines starting with "- " for items. When there are five or more items, give a `table` with the header `item | owner | due | status`.
5. **Check before you reply.** Every item has an owner or "to confirm"; dates use one format (YYYY-MM-DD); no item appears in two sections.
6. Reply with the file name and the two or three items the user most needs to act on.
