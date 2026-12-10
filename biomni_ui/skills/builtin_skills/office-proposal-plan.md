---
title: Project plan, proposal or feasibility study
description: Write a project plan, proposal or feasibility study in Word, with a phased schedule, a budget workbook and a risk table
category: Office
when_to_use: The user asks for a plan, proposal, feasibility study, business case, project brief or 方案 for a project, a grant or an internal decision
avoid: A short status update (office-weekly-report) or a formal government request (office-gov-document)
uses: biomni_ui.office.make_docx, biomni_ui.office.make_xlsx, biomni_ui.office.make_pdf, biomni_ui.report.make_chart
chain: Upstream: the goal, scope, constraints and any data the user gives, read with read_office. Downstream: the budget workbook (office-budget-workbook); make_pdf if the user wants a fixed copy
---
## How to do it
1. **Ask only for what cannot be assumed:** the goal, the deadline, the budget limit, and who decides. Do not invent figures. Mark any missing number "to be estimated" and say what it depends on.
2. **Sections, in this order:** background and goal; current situation and the problem; options considered (at least two, with the trade-off in a table); the recommended plan; schedule (table: phase, activity, owner, dates); resources and budget (refer to the workbook); risks and mitigation (table: risk, likelihood, effect, response); expected results and how they will be measured; limitations.
3. **Numbers come from the user's data or from a tool's output,** and each has its source in the text.
4. **Budget and schedule as workbooks or charts when they carry numbers:** `make_xlsx` for the budget (see office-budget-workbook); `make_chart` plus `figure` for a timeline or a cost split.
5. **Build the file:** `make_docx(title, sections, filename, subtitle="version · date", summary="the recommendation in one sentence")`. Use `make_pdf` only when the user wants a copy that will not change.
6. Reply with the recommendation, the two assumptions the result depends on most, and the file names.
