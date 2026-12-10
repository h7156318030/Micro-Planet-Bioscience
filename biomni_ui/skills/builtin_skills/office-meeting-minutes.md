---
title: Meeting minutes with action items
description: Turn a meeting's notes or transcript into minutes in Word: attendees, topics, decisions, an action table with owners and dates, and open questions
category: Office
when_to_use: The user has notes, a transcript or a recording summary of a meeting and wants minutes, a decision record or a list of action items
avoid: Minutes that must follow a government format (use office-gov-document); a summary of a long document (use office-read-and-summarise)
uses: biomni_ui.office.make_docx, biomni_ui.office.make_ics, biomni_ui.office.read_office
chain: Upstream: notes or transcript pasted by the user, or read with read_office. Downstream: make_ics for the follow-up dates, if the user asks
---
## How to do it
1. **Record only what was said.** Take names, times and places exactly as given. Mark anything unclear as "to confirm". Do not add decisions that were not made.
2. **Structure:** meeting information (date, time, place, chair, attendees, absentees), topics (one short paragraph each), decisions (one line each, with the decision's wording), action items (table: `action | owner | due date | status`), open questions.
3. **Action items need an owner and a date.** If the owner is missing, write "owner to confirm" and list it under open questions.
4. **Build the file:** `make_docx(title, sections, filename, subtitle="date · place", summary=...)`. Put the decisions in the summary line.
5. **Calendar follow-ups (only if the user asks):** for each dated action, call `make_ics` with the summary, the due date as `start` (all day, `YYYY-MM-DD`), and the owner in `description`.
6. Reply with the file names and the open questions that need an answer.
