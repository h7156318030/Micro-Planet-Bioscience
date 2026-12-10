---
title: Journal-club or group-meeting talk about one paper, with the paper's own figures
description: Build a slide deck that presents one open-access paper: its background, question, methods, each key figure with its label and a reading of it, the conclusions, the limits and discussion questions. The figures are the paper's own, saved from its open-access record.
category: Literature
when_to_use: The user asks for a journal club, a group-meeting literature talk, a paper presentation (汇报, 文献分享, 组会) or slides about a specific paper or a recent paper on a topic
avoid: Slides without the paper's figures when the paper is open access (fetch them first). Drawn or generated pictures standing in for the paper's figures. More than five bullets on a slide. A talk with no storyline (a pile of figures with no message)
uses: biomni_ui.paper_figures.paper_figures, biomni_ui.report.make_deck, biomni_ui.deck_render.render_deck, look_at_image, read_office
chain: Upstream: the paper (PMCID, PMID or DOI), or a topic from which a recent open-access paper is chosen. Downstream: the .pptx and the rendered pages for the user to present; speaker notes for each slide
---
## How to do it
1. **Ask only what changes the talk.** Audience (the lab, or mixed), length (default 15–20 minutes), and the paper. If the user asks for "the latest paper" on a topic, pick one with an open-access full text from the last year, in the user's field; say why you chose it (journal, date, link to the topic) and show the choice before going on. In plan mode this is part of the plan.
2. **Get the paper's own figures.** Call `paper_figures(<PMCID, PMID or DOI>)`. Read its `notes`:
   - if it says there is no open-access full text, tell the user and ask for a PDF or another paper. Do not draw substitute figures.
   - if it lists figures, keep the labels and captions exactly as the paper gives them.
3. **Read the full text** (the article's methods and results), then write the storyline as a list of slides before building anything. Use this order, one message per slide:
   title and authors → background and the gap → the question and hypothesis → design and methods overview → **one slide per key figure** (use `layout: "figure"`, the figure's `file`, its `caption`, and 2–3 bullets: what to look at, what it shows, how strong the evidence is) → main conclusions → limits and a critical view → what it means for our group → two or three discussion questions.
4. **Each slide** has a heading that states the point as a full sentence, a `source` (DOI or PMID), and `notes` with about 60 seconds of speech.
5. **Build and check.** `make_deck(title, slides, filename, subtitle="date · presenter")`. Then `render_deck(<file>.pptx)` and look at each page with `look_at_image`: text overflowing a box, a picture cut off or unclear, a picture that does not match its heading. Fix a failing page once, render again, and list what still fails.
6. **Reply** with the file name, the outline (one line per slide), the figures used with their labels, the paper's licence from `paper_figures`, and anything the user must check (numbers, claims, licence before any public use).
