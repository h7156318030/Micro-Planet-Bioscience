---
title: Revise a Word document together with the researcher
description: Work in the Word file the researcher has open: read their comments and tracked changes, make the edits they ask for as tracked changes, answer each comment, and leave what is theirs to decide, round after round
category: Office
when_to_use: The user has a Word document open and asks for a revision, polishing, a response to reviewers' or colleagues' comments, a round of review together, or says "go through my comments"
avoid: Rewriting the whole document when only parts were asked for. Accepting or rejecting the researcher's own tracked changes unless they ask. Saving the file (they save). A document that is not open in Word (open it with the researcher, or use the files tools for a copy)
uses: word_list, word_read, word_selection, word_edit, word_insert, word_comment, word_review, ask_user
chain: Upstream: the open document and the researcher's marks in it. Downstream: the researcher reads the tracked changes, accepts or rejects them, and saves; the next round starts from what they left
---
## How to do it
1. **Find the document**: `word_list`, then take it by name. Read all of it with `word_read` (in parts if it is long): the numbered paragraphs, then the comments and the tracked revisions, each with a `#` number. If the researcher selected something ("this sentence"), read `word_selection` first.
2. **Make a short plan and say it in two lines**: which comments you will act on, which edits, which you will only answer. If a comment is unclear or two comments ask for opposite things, ask the researcher before touching the text (`ask_user`).
3. **For each comment, in order of the document:**
   - If it asks for a change: make it with `word_edit` (exact old and new text; only the differing words are marked as a tracked change) or `word_insert`; read the paragraph back from the reply; then `word_review` with `action: reply` and a line on what you changed ("Changed to … because …"). **Do the round in few calls**: send all the edits of the round together in one `word_edit` with `edits` (a list of old/new/paragraph), then all the answers in one `word_review` with `replies` (a list of number/text). Comment numbers are per thread, so a reply never moves another comment's number.
   - If it asks a question or you disagree: `word_review reply` with the answer or your reason; do not change the text.
   - Mark it resolved (`word_review resolve`) only after you answered it, and only if the researcher's comment was a request that is now done; leave a question open for them.
4. **Their tracked changes are theirs.** Read them so your edits fit around them, but do not accept or reject them unless they ask; if they do, `word_review accept` or `reject` (asked each time), one by number or all of one author's.
5. **Things you were not asked**: a mistake you noticed elsewhere (a number that does not match, a term used two ways) goes in a `word_comment` on the spot, not as a silent fix.
6. **Check your work**: read the changed paragraphs again; the tracked changes must say what you meant, and nothing else must have moved. Never say a change was made that you did not read back.
7. **End the round with a short list**: what you changed (paragraph numbers), what you answered, what is left for them to decide, and any comment you did not understand. Tell them the file is not saved: they save it, or ask you to (a save is asked each time).

## Cautions
- Keep the author's voice and terms; improve clarity, not style, unless asked. Keep numbers, names, citations and units exactly as written unless the comment says they are wrong.
- A tracked change must be small: one sentence or less. A whole paragraph rewritten in one go cannot be reviewed.
- Word must be running with the document open; if it is not, say so instead of starting it.
