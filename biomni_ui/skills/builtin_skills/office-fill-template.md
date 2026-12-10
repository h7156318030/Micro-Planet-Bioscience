---
title: Fill a Word template with the user's values
description: Find the {{placeholders}} in a Word template, collect the values from the user, fill them into a copy, and report anything left blank
category: Office
when_to_use: The user has a Word template with blanks (a letter, form, certificate, offer, notice or agreement with fields) and wants it filled in
avoid: Signatures, identity or account numbers the user did not give, and dates of signing. Those are left for the user to write
uses: biomni_ui.office.read_office, biomni_ui.office.fill_docx
chain: Upstream: the template and the user's values. Downstream: the filled copy, which the user checks and signs
---
## How to do it
1. **Find the placeholders.** Call `read_office(template)`. Placeholders look like `{{name}}`. List each name once. If the template has none, say so and ask which words are the blanks.
2. **Collect the values from the user.** Ask for all missing values in one message, with the name of each field and an example. Use only values the user gives you or that are in the files they provided.
3. **Never invent** identifiers, amounts, dates of signing, signatures or contact details. Leave those placeholders unfilled and say which ones.
4. **Fill a copy:** `fill_docx(template, {"name": "...", "date": "..."}, filename="<name>_filled")`. The template is not changed.
5. **Check the result** with `read_office` on the copy: the values appear where expected, and no `{{` remains except the ones you were told to leave.
6. Reply with the copy's file name and the list of placeholders still unfilled.
