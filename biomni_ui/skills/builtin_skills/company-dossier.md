---
title: Company dossier: profile, team, funding, pipeline and recent events
description: Build a fixed-structure profile of a company, with its clinical pipeline table, funding and recent events, and say for each missing field what was searched. Covers Chinese and foreign companies.
category: Company and pipeline
when_to_use: The user asks about a company: its basic information, founders and management, financing, clinical programmes or progress, its pipeline, partners or recent news
avoid: A profile that leaves a field out instead of writing "not found" with the sources checked. Decorative pictures (a pipeline stage chart is the only picture worth adding). Claims about a company without a source
uses: biomni_ui.clinical.clinical_lookup, read_webpage, web_search, biomni_ui.office.make_docx, biomni_ui.report.make_deck
chain: Upstream: the company name as the user wrote it (Chinese, short or English). Downstream: a document or a deck the user reads; the app does not send it anywhere
---
## How to do it
1. **Name first.** Search the company under its full Chinese name, its short name and its English name. Drop a leading city name and company-form words (技术公司, 有限公司, 集团, Inc., Ltd.) for the search, but keep them in the report's title. If two companies share the name, say which one you used and why.
2. **Fill the fixed fields, in this order.** Every field gets its content or the words "not found (searched: <sources>)". Never drop a field:
   - **Basic information**: founding date, headquarters, type (listed, private, subsidiary), official website.
   - **Founders and core team**: names and roles, with the source of each name.
   - **Financing**: each round with its date, amount and investors; "not disclosed" when the source gives no amount.
   - **Technology platform**: what the company works on, in one or two sentences.
   - **Pipeline table**: product, target, indication, stage, registry number (NCT for ClinicalTrials.gov, CTR for the China registry), latest progress with its date, source.
   - **Partnerships and licences**: partner, scope, date.
   - **Recent major events**: a timeline of the last 24 months, one line per event with its date and source.
   - **Information gaps**: what you could not find and where you looked.
   - **Sources**: a list of the links used.
3. **Search order**: the company's own site and press releases first; then the clinical registries (ClinicalTrials.gov and the China registry); then company databases and financing news; then papers for the science. Use `clinical_lookup` for the trial lists.
4. **Give a five-line summary first**, then the full profile.
5. **Output.** A document (`make_docx`) or a deck (`make_deck`). If a deck, one slide per block; the pipeline table is a table, not a picture.
