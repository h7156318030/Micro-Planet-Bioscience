---
title: Dates in a document to calendar events
description: Find the meetings, deadlines and reminders in a document or a message, check each date with the user, and write an .ics file that calendars can import
category: Office
when_to_use: The user asks to put deadlines or meetings into a calendar, or to make a calendar file from a list of dates in a document
avoid: Creating events in the user's calendar directly: the app writes a file, and the user imports it. Guessing a time or a time zone the user did not give
uses: biomni_ui.office.make_ics, biomni_ui.office.read_office
chain: Upstream: the document read with read_office, or the dates the user lists. Downstream: the user imports the .ics into Outlook, Apple Calendar or Google Calendar
---
## How to do it
1. **List every date you find** with its source sentence. Put them in a short table for the user: `event | date | time | source`.
2. **Confirm anything unclear** before writing the file: a date without a year, a time without a day, or two dates for one event.
3. **Times:** use `start` as `YYYY-MM-DD HH:MM` only when the user gave a time. Otherwise use `YYYY-MM-DD` for an all-day event. Never guess a time zone; the file uses the local time of whoever opens it.
4. **Reminders:** `alarm_minutes` defaults to 15 minutes before each timed event. All-day events get no reminder in this version; if the user wants one, say so and let them set it in their calendar. Pass `None` to leave out reminders for timed events too.
5. **Build:** `make_ics([{ "summary": ..., "start": ..., "end": ..., "location": ..., "description": ... }], filename="calendar")`.
6. Reply with the file name, the number of events, and how to import it (open the file).
