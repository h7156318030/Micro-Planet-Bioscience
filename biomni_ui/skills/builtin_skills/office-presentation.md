---
title: Slide deck with a clear storyline
description: Plan the storyline of a PowerPoint deck, one message per slide, with sources and speaker notes, and build it with make_deck
category: Office
when_to_use: The user asks for slides, a deck, a presentation or a talk, or wants an existing deck read, checked or extended
avoid: A one-page document (use make_docx). A poster or a deck that must follow a corporate template: say so and build a plain deck only. A talk about one paper (use journal-club-deck, which fetches the paper's own figures)
uses: biomni_ui.report.make_deck, biomni_ui.report.make_chart, biomni_ui.office.read_office
chain: Upstream: the message of the talk, the audience and the data, or the existing deck read with read_office. Downstream: speaker notes for the user
---
## How to do it
1. **Ask for the audience, the time available and the one message the talk must leave.** If unknown, assume a 15-minute talk for a mixed audience and say so.
2. **Outline first.** Write the title of each slide as a full sentence that states its point (for example "Dose response is flat above 10 mg"). Aim for one slide per two or three minutes. Then show the outline to the user before building.
3. **Each slide:** one message, at most five bullets of about 15 words, a table or chart if the content is a comparison, and a `source` for every slide with numbers or claims.
4. **Speaker notes** (`notes`): what to say in about 60 seconds for each slide.
5. **Build:** `make_deck(title, slides, filename, subtitle="date · presenter")`. Charts come from `make_chart` and go in `figure`.
6. **Check:** call `read_office` on the deck. Each slide has a message, a source where needed, and no bullet repeats the title.
7. Reply with the file name, the outline in one line per slide, and the list of sources still to verify.
