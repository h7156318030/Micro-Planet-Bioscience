---
title: Referee-grade scientific literature synthesis and prose revision
description: Write referee-grade scientific literature reviews using progressive retrieval (compact search, bidirectional citation-graph expansion, batch DOI retraction audit, and section-targeted PDF reading) in analytical prose
category: Literature & evidence
when_to_use: Writing an authoritative literature synthesis, peer-review response, or deep manuscript revision backed by verified primary sources
avoid: Writing bulleted paper-by-paper summaries, citing unverified or retracted DOIs, or dumping full PDFs into context
uses: fast_connector, expand_citations, verify_dois, pdf_section_read
---

# Referee-Grade Scientific Literature Review

## Retrieval Protocol (Fast, Low-Bandwidth, High-Recall)
1. **Compact Sweep**: Run `pubmed_search`, `europepmc_search`, and `openalex_search` in parallel to collect compact metadata without downloading full texts.
2. **Citation-Graph Walk**: Pick the 2–3 highest-signal seed papers and call `expand_citations(doi)` to pull both foundational backward references and recent forward citing/contesting studies in one call.
3. **Retraction & Verification Audit**: Run `verify_dois(dois)` before citing any paper. Flag any paper with `retracted: true` and never cite a retracted claim as established fact.
4. **Section-Targeted PDF Reading**: For downloaded PDFs, call `pdf_outline(path)` first and read only the needed sections (`pdf_read_section(path, "Results")`) instead of dumping entire PDFs into context.

## Writing Discipline
- **Synthesis, not a reading list**: Organize by scientific claim, mechanism, or contradiction—not one bullet per paper.
- **Topic sentences carry the argument**: Open each paragraph with your synthesized finding, then anchor it with inline verified citations.
- **Calibrate confidence**: Distinguish Phase-3 RCTs, single-cohort studies, preprints, and unresolved controversies explicitly.
