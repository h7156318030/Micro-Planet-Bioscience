---
title: Chinese party and government document (公文)
description: Draft a notice, request, report or letter in the body layout of a Chinese party or government document, using make_docx with style gov
category: Office
when_to_use: The user asks for 通知, 请示, 报告, 函, 纪要 or another 公文 in the standard layout, or for a document for an official office
avoid: Ordinary business documents (use office-proposal-plan or office-weekly-report). Red-header paper, the issuing seal and the document number are not produced by this skill
uses: biomni_ui.office.make_docx (style="gov")
chain: Upstream: the facts and the wording the user gives. Downstream: the user prints it on the official template and adds the header, number and seal
---
## How to do it
1. **Pick the document type** and write the title as it is used in practice: `关于<matter>的<type>`, where the type is 通知 (notice), 请示 (request for instructions), 报告 (report), or 函 (letter).
2. **Structure by the standard's levels:** first level `一、`, second level `（一）`, third level `1.`. Put these numbers in the heading text yourself; the layout does not number headings.
3. **Keep to one matter per 请示.** A request asks for approval and says what approval is wanted. A 报告 reports and does not ask for approval.
4. **Use the user's date format.** Ask if it is unclear. Do not invent a document number, a signing date or a signatory.
5. **Build the file:** `make_docx(title, sections, filename, style="gov", subtitle="")`. The gov style uses 方正小标宋 for the title, 黑体 and 楷体 for headings, 仿宋 for the body, 28 pt line spacing and the standard margins. If those fonts are not installed, Word substitutes others: tell the user.
6. Tell the user what the file does not include: the red header, the document number, the seal and the signature block. They add these on the official template.
