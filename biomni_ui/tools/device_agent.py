"""The agent's tools for the browser and for this computer, and the permission gate in front of them.

The tools are offered only when the user has switched the matching control on in Settings, and that switch is the consent. Each call then passes
the gate: a sign-in or check page is not passed by the agent, and a credential or card field is never filled. The browser and computer steps
run without a question (ASK_EACH_STEP is False; released_in_chat, applied by the runner's permit). A click or key that can submit, buy, pay,
send, delete or sign in still asks in a chat task, and a background task refuses it, since nothing can be asked there.
"""

from __future__ import annotations

import uuid
from typing import Any, Callable

from biomni_ui.tools import browser_tool as bt
from biomni_ui.tools import computer_tool as ct
from biomni_ui.tools import office_tool as ot
from biomni_ui.tools import uia_tool as ut
from biomni_ui.tools import word_tool as wt


def _spec(name: str, description: str, props: dict[str, Any], required: list[str]) -> dict[str, Any]:
    props = {"title": {"type": "string", "description": "A short human title of this step, in the user's language."}, **props}
    return {"type": "function", "name": name, "description": description,
            "parameters": {"type": "object", "properties": props, "required": ["title", *required], "additionalProperties": False}}


BROWSER_SPECS: list[dict[str, Any]] = [
    _spec("browser_open", "Open a web address in the user's browser. Give a full https:// address. The page is then read with browser_read.",
          {"url": {"type": "string", "description": "The full address."}}, ["url"]),
    _spec("browser_read", "Read the open page: its text, and a numbered list of its links, buttons, fields, check boxes and editors (also those in frames and web components). Use the numbers as refs for the other browser tools. "
          "mode tree gives the page's structure (headings, tables, lists, regions) instead of the flat text; ref reads only one element (a table, a panel).",
          {"max_chars": {"type": "integer", "description": "How many characters of text to return (500 to 40000)."},
           "mode": {"type": "string", "description": "text (default) or tree."}, "ref": {"type": "integer", "description": "Read only this element (leave it out to read the whole page)."}}, []),
    _spec("browser_click", "Click an element of the open page by its ref number (from browser_read). button right or middle, or double true for a double click. A tab the click opens is reported.",
          {"ref": {"type": "integer", "description": "The ref number."}, "button": {"type": "string", "description": "left (default), right or middle."},
           "double": {"type": "boolean", "description": "Double-click."},
           "read_after": {"type": "boolean", "description": "Read the page after the click, in the same call (the result then holds the page as browser_read would give it): use it when you will check what the click did, instead of a second call."}}, ["ref"]),
    _spec("browser_hover", "Move the mouse over an element: a menu that opens on hover, a tooltip. Then read the page again.",
          {"ref": {"type": "integer", "description": "The ref number."}}, ["ref"]),
    _spec("browser_drag", "Drag one element onto another (a slider handle, a card into a column, a file onto a drop area).",
          {"ref": {"type": "integer", "description": "The element to drag."}, "to_ref": {"type": "integer", "description": "The element to drop it on."}}, ["ref", "to_ref"]),
    _spec("browser_check", "Switch a check box, radio button or toggle on or off, and read it back.",
          {"ref": {"type": "integer", "description": "The ref number."}, "checked": {"type": "boolean", "description": "true to check (default), false to uncheck."}}, ["ref"]),
    _spec("browser_wait_for", "Wait until some text appears on the page (or, with gone true, disappears): a result after a search, a message after a save. Up to 30 seconds.",
          {"text": {"type": "string", "description": "The text."}, "gone": {"type": "boolean", "description": "Wait for it to disappear."}, "seconds": {"type": "number", "description": "How long to wait."}}, ["text"]),
    _spec("browser_tabs", "The agent's own tabs: list them, open a new one (action new, with url), select one by its number (select, index) or close one (close, index). A link that opens in a new tab is reported by browser_click. The researcher's own tabs are never listed or used.",
          {"action": {"type": "string", "description": "list, new, select or close."}, "url": {"type": "string", "description": "For new: the address."}, "index": {"type": "integer", "description": "For select or close: the tab number."}}, []),
    _spec("browser_console", "What the page's console and network said lately: errors, warnings, page errors, failed requests and responses with status 400 or more. Use it when a page does not do what it should.",
          {"limit": {"type": "integer", "description": "How many lines (1 to 80)."}}, []),
    _spec("browser_type", "Type text into a field of the open page by its ref number. Set submit to press Enter after typing.",
          {"ref": {"type": "integer", "description": "The ref number of the field."}, "text": {"type": "string", "description": "The text."},
           "submit": {"type": "boolean", "description": "Press Enter after typing."}}, ["ref", "text"]),
    _spec("browser_press", "Press one key in the open page, such as Enter, Tab, Escape or ArrowDown.", {"key": {"type": "string", "description": "The key."}}, ["key"]),
    _spec("browser_scroll", "Scroll the open page.", {"direction": {"type": "string", "description": "up or down."},
                                                     "amount": {"type": "integer", "description": "Pixels (100 to 3000)."}}, []),
    _spec("browser_back", "Go back to the previous page in the browser.", {}, []),
    _spec("browser_wait", "Wait for the page to load or change (up to 15 seconds).", {"seconds": {"type": "number", "description": "Seconds."}}, []),
    _spec("browser_screenshot", "Take a picture of the open page; look at it with look_at_image. With ref, a picture of that element only (a chart, a table); with full_page, the whole length of the page.",
          {"ref": {"type": "integer", "description": "Picture only this element (leave it out for the whole page)."}, "full_page": {"type": "boolean", "description": "The whole page, not only what is on screen."}}, []),
    _spec("browser_find", "Find the elements of the open page whose label or text contains the words, with their ref numbers. Use it on a long page.",
          {"text": {"type": "string", "description": "Words of the label or text."}}, ["text"]),
    _spec("browser_choose", "Pick an option of a drop-down list of the open page, by its visible text.",
          {"ref": {"type": "integer", "description": "The ref number of the list."}, "option": {"type": "string", "description": "The option's text."}},
          ["ref", "option"]),
    _spec("browser_upload", "Attach a file from the app's own folders (ui_data or workspace) to the open page, such as a resume or a picture for an article. The ref is the file field, or the "
          "upload button itself (an editor's picture button, marked [picks a file]): no menu has to be opened and no file dialog shows.",
          {"ref": {"type": "integer", "description": "The ref number of the file field or of the upload button."}, "path": {"type": "string", "description": "The file's path."}},
          ["ref", "path"]),
    _spec("browser_form", "Do a whole form or editor page BY THE NAMES of its controls, in one call, without reading ref numbers first: fields (label, text), uploads (label, path), pastes (label, path of an .html file), "
          "choices (label, option), checks (label, checked) and at most one button to click (its label) at the end. The page is read for you and each label is matched to its control; if a label matches none or "
          "several, NOTHING is done and the controls are listed, so you can name them better. The page is read again when done (read_after), so there is nothing more to check. A button that sends, "
          "publishes, pays or deletes is asked each time.",
          {"fields": {"type": "array", "description": "Text fields: each {label, text}.", "items": {"type": "object", "properties": {"label": {"type": "string"}, "text": {"type": "string"}}, "required": ["label", "text"]}},
           "uploads": {"type": "array", "description": "File fields: each {label, path}.", "items": {"type": "object", "properties": {"label": {"type": "string"}, "path": {"type": "string"}}, "required": ["label", "path"]}},
           "pastes": {"type": "array", "description": "Rich text editors: each {label, path} of an .html file.", "items": {"type": "object", "properties": {"label": {"type": "string"}, "path": {"type": "string"}}, "required": ["label", "path"]}},
           "choices": {"type": "array", "description": "Drop-down lists: each {label, option}.", "items": {"type": "object", "properties": {"label": {"type": "string"}, "option": {"type": "string"}}, "required": ["label", "option"]}},
           "checks": {"type": "array", "description": "Boxes and switches: each {label, checked}.", "items": {"type": "object", "properties": {"label": {"type": "string"}, "checked": {"type": "boolean"}}, "required": ["label"]}},
           "click": {"type": "string", "description": "The label of ONE button to click last (for example Save as draft)."},
           "read_after": {"type": "boolean", "description": "Read the page when done (default true)."}}, []),
    _spec("browser_batch", "Do several steps of the open page in ONE call: for a form or an editor, fill the fields, choose, tick, upload, paste, and then at most one final click, instead of one call each. "
          "`actions` is a list of {tool, args} with the tools browser_fill, browser_type, browser_choose, browser_check, browser_upload, browser_paste_html, browser_press, browser_hover, browser_wait_for, browser_find. "
          "A click may only be the LAST action (it can change the page, so the refs after it are not known); each action is checked as if it were called alone, and the batch stops at the first one that fails. "
          "The refs must come from a read you just made. Read the page after the batch to check it.",
          {"read_after": {"type": "boolean", "description": "Read the page when the batch is done, in the same call: the check of what you just did, without a second call."},
           "actions": {"type": "array", "description": "Each: {\"tool\": \"browser_fill\", \"args\": {...the arguments of that tool...}}.",
                       "items": {"type": "object", "properties": {"tool": {"type": "string"}, "args": {"type": "object"}}, "required": ["tool", "args"]}}}, ["actions"]),
    _spec("browser_paste_html", "Paste formatted text (an .html file of the app's folders, for example article.html from wechat_html) into an editor of the open page, as Ctrl+V would, but without "
          "the computer's clipboard: it works with the screen locked and leaves the person's clipboard alone. Click or find the editor first, then give its ref.",
          {"ref": {"type": "integer", "description": "The ref number of the editor (a rich text box)."}, "path": {"type": "string", "description": "Path of the .html file."}}, ["ref", "path"]),
    _spec("browser_fill", "Type into several fields of the open page in one step. Password, code and card or identity number fields are never filled.",
          {"fields": {"type": "array", "description": "Each item: {\"ref\": number, \"text\": string}.",
                      "items": {"type": "object", "properties": {"ref": {"type": "integer"}, "text": {"type": "string"}}, "required": ["ref", "text"]}}},
          ["fields"]),
    _spec("browser_media", "List the video and audio of the open page with their captions, and take a few still frames of each video to look at "
          "with look_at_image. The sound itself is not heard: the captions carry the speech.",
          {"frames": {"type": "integer", "description": "Frames per video (1 to 6)."}}, []),
    _spec("browser_resume", "Continue after the researcher has finished a sign-in, a one-time code or a check in the browser window. The page is "
          "checked again first. The agent never does these steps itself.", {}, []),
]
# While a page waits for the researcher (a sign-in, a code, a check), only these steps run; the others are refused until browser_resume.
WAIT_OK = ("browser_read", "browser_screenshot", "browser_wait", "browser_media", "browser_resume", "browser_console", "browser_tabs")
COMPUTER_SPECS: list[dict[str, Any]] = [
    _spec("computer_screenshot", "Take a picture of this computer's whole screen; look at it with look_at_image before clicking.", {}, []),
    _spec("computer_click", "Click at a position on the screen, in pixels from the top-left corner (take a screenshot first).",
          {"x": {"type": "integer", "description": "Horizontal pixel."}, "y": {"type": "integer", "description": "Vertical pixel."},
           "button": {"type": "string", "description": "left, right or middle."}, "double": {"type": "boolean", "description": "Double-click."}},
          ["x", "y"]),
    _spec("computer_drag", "Drag from one screen position to another.",
          {"x1": {"type": "integer"}, "y1": {"type": "integer"}, "x2": {"type": "integer"}, "y2": {"type": "integer"}}, ["x1", "y1", "x2", "y2"]),
    _spec("computer_scroll", "Scroll the mouse wheel: positive clicks scroll up, negative scroll down.",
          {"clicks": {"type": "integer", "description": "Wheel clicks."}}, ["clicks"]),
    _spec("computer_type", "Type text where the keyboard focus is on this computer. Asked each time.", {"text": {"type": "string", "description": "The text."}}, ["text"]),
    _spec("computer_key", "Press one key or a key combination on this computer, such as enter, tab, esc or ctrl+s. Asked each time.",
          {"key": {"type": "string", "description": "The key or combination."}}, ["key"]),
    _spec("computer_wait", "Wait for the screen to change (up to 15 seconds).", {"seconds": {"type": "number", "description": "Seconds."}}, []),
    _spec("computer_open_program", "Start a program by its name, such as Word, Excel, PowerPoint, WPS or Notepad. Asked each time.",
          {"name": {"type": "string", "description": "The program's name."}}, ["name"]),
    _spec("computer_move", "Move the mouse to a position without clicking (a menu or tooltip that opens on hover). Then take a screenshot.",
          {"x": {"type": "integer", "description": "Horizontal pixel."}, "y": {"type": "integer", "description": "Vertical pixel."}}, ["x", "y"]),
    _spec("computer_zoom", "A closer, enlarged picture of one part of the screen (small text, an icon, a table row). Give two opposite corners in screen pixels; look at it with look_at_image.",
          {"x1": {"type": "integer"}, "y1": {"type": "integer"}, "x2": {"type": "integer"}, "y2": {"type": "integer"}, "scale": {"type": "number", "description": "1 to 4 (default 2)."}}, ["x1", "y1", "x2", "y2"]),
    _spec("computer_window", "Maximize, minimize or restore the window whose title contains the text. It never closes a window.",
          {"title": {"type": "string", "description": "Part of the window's title."}, "state": {"type": "string", "description": "maximize, minimize or restore."}}, ["title", "state"]),
    _spec("computer_windows", "List the titles of the visible windows on this computer, to see what is open.", {}, []),
    _spec("computer_focus", "Bring the window whose title contains the text to the front, so that typing goes into it.",
          {"title": {"type": "string", "description": "Part of the window's title."}}, ["title"]),
    _spec("computer_paste", "Type any text (including Chinese) at the keyboard focus, through the clipboard. Asked each time; the clipboard is replaced.",
          {"text": {"type": "string", "description": "The text."}}, ["text"]),
]
# Word, Excel and PowerPoint, through the computer switch (word_tool.py, office_tool.py). Reading is covered by the computer grant. A write that leaves a trace the researcher can undo
# (a tracked Word edit, an insertion, a comment, a write into empty cells) runs without a question; saving, an untracked edit, an overwrite and a PowerPoint edit are asked each time.
_DOC = {"name": {"type": "string", "description": "Part of the document's name or path (the active one when empty)."}}
WORD_SPECS: list[dict[str, Any]] = [
    _spec("word_list", "List the Word documents open on this computer: name, file, unsaved changes, paragraphs, comments, revisions, pictures. Word must already be open. Look here first: a document is always taken by name.", {}, []),
    _spec("word_read", "Read an open Word document as numbered paragraphs [n] (as it reads now, tracked deletions left out), followed by its comments and tracked revisions with their paragraph numbers. "
          "Read before you change anything.",
          {**_DOC, "first": {"type": "integer", "description": "First paragraph to read (default 1)."}, "last": {"type": "integer", "description": "Last paragraph (default: to the end)."},
           "max_chars": {"type": "integer", "description": "How many characters to return (500 to 40000)."}}, []),
    _spec("word_selection", "What the researcher has selected in the document right now, or where their cursor is, with the paragraph around it. Use it when they say 'this sentence' or 'here'.", _DOC, []),
    _spec("word_marked", "List the passages a person MARKED in an open Word document, by mark and with their paragraph numbers: highlighter colours (yellow, green, pink...), text colours (red, blue...), "
          "underlines and strikethroughs. word_read gives the text only; a sentence the person coloured looks like any other until you ask here. word_read puts ⚑ before a paragraph that has a mark. "
          "Use it when the person says they marked, coloured, highlighted, underlined or struck something. `kinds` narrows it (highlight, color, underline, strike).",
          {**_DOC, "kinds": {"type": "string", "description": "Comma list of highlight, color, underline, strike (default all)."},
           "first": {"type": "integer", "description": "First paragraph."}, "last": {"type": "integer", "description": "Last paragraph (default: the end)."}}, []),
    _spec("word_edit", "Change exact text in an open Word document in place, as a tracked change the researcher can accept or reject (only the words that differ are marked). `old` must be found "
          "once, exactly as word_read shows it; otherwise nothing changes and the reply says why. The reply reads the paragraph back.",
          {**_DOC, "old": {"type": "string", "description": "The exact current text."}, "new": {"type": "string", "description": "The replacement text."},
           "paragraph": {"type": "integer", "description": "Paragraph number, to look only there (use it when the text appears more than once)."},
           "track": {"type": "boolean", "description": "Track the change (default: yes, except in a document you created and have not saved, where it is not tracked). Untracked edits of the researcher's document are asked each time."},
           "edits": {"type": "array", "description": "Several edits in ONE call (a review round: all the changes the comments ask for): each {old, new, paragraph?}, done in order. Use this instead of old/new.",
                     "items": {"type": "object", "properties": {"old": {"type": "string"}, "new": {"type": "string"}, "paragraph": {"type": "integer"}}, "required": ["old", "new"]}}}, []),
    _spec("word_insert", "Add text to an open Word document: at the end (default), at the end of a paragraph (paragraph_end), as a new paragraph after one (after_paragraph), or right after a piece of "
          "text (after_text, e.g. to add to the end of a sentence). Tracked by default. The reply reads the paragraph back. The document is not saved by this step.",
          {**_DOC, "text": {"type": "string", "description": "The text to add (at most 20000 characters)."},
           "where": {"type": "string", "description": "end, paragraph_end, after_paragraph or after_text."},
           "paragraph": {"type": "integer", "description": "Paragraph number for paragraph_end and after_paragraph."},
           "after": {"type": "string", "description": "For after_text: the exact text to add after (found once)."},
           "track": {"type": "boolean", "description": "Track the change (default: yes, except in a document you created and have not saved, where it is not tracked). Untracked insertions into the researcher's document are asked each time."}}, ["text"]),
    _spec("word_comment", "Add a comment in the margin of an open Word document, anchored on exact text (found once).",
          {**_DOC, "text": {"type": "string", "description": "The comment."}, "on": {"type": "string", "description": "The exact text to anchor it on."},
           "paragraph": {"type": "integer", "description": "Paragraph number, to look only there."}}, ["text", "on"]),
    _spec("word_review", "Work through the marks a person left in an open Word document, as a reviewer does: reply to a comment (action reply), mark it done (resolve), or accept or reject a tracked "
          "revision (accept, reject). `number` is the # that word_read shows next to each comment and revision. Accept or reject with number 0 takes every revision of `author` (every one when "
          "no author is given): do that only when the researcher asked for it. A replacement is two revisions side by side (the inserted words and the deleted words): accept or reject both. Replying and resolving leave a trace; accepting and rejecting change the text and are asked each time.",
          {**_DOC, "action": {"type": "string", "description": "reply, resolve, accept or reject."}, "number": {"type": "integer", "description": "The # of the comment or revision (0: every revision, for accept or reject)."},
           "text": {"type": "string", "description": "For reply: what to answer."}, "author": {"type": "string", "description": "For accept or reject with number 0: only this author's revisions."},
           "replies": {"type": "array", "description": "Answer several comments in ONE call: each {number, text} (comment numbers are per thread and do not move when a reply is added). Use this instead of action, number and text.",
                       "items": {"type": "object", "properties": {"number": {"type": "integer"}, "text": {"type": "string"}}, "required": ["number", "text"]}}}, []),
    _spec("word_picture", "Insert a picture file into an open Word document at the end of a paragraph (or of the document), or replace picture number `replace`. Replacing is asked each time.",
          {**_DOC, "path": {"type": "string", "description": "Path of the picture file (png, jpg, gif, bmp, tif, emf, wmf, svg)."},
           "paragraph": {"type": "integer", "description": "Paragraph to put it at the end of (default: the end of the document)."},
           "replace": {"type": "integer", "description": "Number of the picture to replace (from the pictures count; 1 is the first)."},
           "width_cm": {"type": "number", "description": "Width in centimetres (default: 90% of the text width; the proportions are kept and the picture is centred)."}}, ["path"]),
    _spec("word_format", "Style and format paragraphs of an open Word document: `style` (title, subtitle, heading 1, heading 2, heading 3, quote, caption, list bullet, list number, normal), bold, italic, "
          "size in points, align (left, center, right, justify), colour (RRGGBB), space_after in points. Use it after writing: a title, headings, a caption under each picture, centred figures. "
          "Several paragraphs with different settings go in ONE call as `ops` (a title, the headings and the captions of a whole piece). In a document you created and have not saved, leave `track` out: it is not tracked; formatting the researcher's own document is tracked like an edit.",
          {**_DOC, "first": {"type": "integer", "description": "First paragraph number (for one setting; or use ops)."}, "last": {"type": "integer", "description": "Last paragraph number (default: the first)."},
           "ops": {"type": "array", "description": "Many settings in one call: each {first, last?, style?, bold?, italic?, size?, align?, color?, space_after?}.",
                   "items": {"type": "object", "properties": {"first": {"type": "integer"}, "last": {"type": "integer"}, "style": {"type": "string"}, "bold": {"type": "boolean"}, "italic": {"type": "boolean"},
                                                              "size": {"type": "number"}, "align": {"type": "string"}, "color": {"type": "string"}, "space_after": {"type": "number"}}, "required": ["first"]}},
           "style": {"type": "string"}, "bold": {"type": "boolean"}, "italic": {"type": "boolean"}, "size": {"type": "number"}, "align": {"type": "string"}, "color": {"type": "string"},
           "space_after": {"type": "number"}, "track": {"type": "boolean", "description": "Track the formatting (default: as for word_insert)."}}, []),
    _spec("word_compose", "Write a whole NEW piece in Word in ONE call: `blocks` is the document in order, each {type, text} with type title, subtitle, heading, paragraph, bullet, number, quote or caption, or "
          "{type: picture, path, width_cm?}. Styles are set (title and subtitle and captions centred), pictures are fitted to the page width and centred, nothing is tracked and nothing is saved. An empty "
          "unsaved document that is already open is used. Use it instead of word_create, word_insert, word_format and word_picture one after another; the reply says what the document holds, so you need not read it back. "
          "For changes to a document that already has text, use word_edit, word_insert and word_format.",
          {"blocks": {"type": "array", "description": "The document in order.",
                      "items": {"type": "object", "properties": {"type": {"type": "string", "description": "title, subtitle, heading, paragraph, bullet, number, quote, caption or picture."},
                                                                  "text": {"type": "string"}, "path": {"type": "string", "description": "For a picture: the file."},
                                                                  "width_cm": {"type": "number"}, "bold": {"type": "boolean"}, "align": {"type": "string"}, "size": {"type": "number"}, "color": {"type": "string"}},
                                "required": ["type"]}}}, ["blocks"]),
    _spec("word_create", "Make a new empty Word document in the running Word, with optional starting text. It is not saved.", {"text": {"type": "string", "description": "Starting text."}}, []),
    _spec("word_save", "Save an open Word document to its own file, or to a new path (which must not exist). Asked each time. A document that has no file yet needs a path.",
          {**_DOC, "path": {"type": "string", "description": "A new file path ending in .docx (or .pdf)."}}, []),
]
EXCEL_SPECS: list[dict[str, Any]] = [
    _spec("excel_list", "List the Excel workbooks open on this computer with their sheets and used ranges. Excel must already be open.", {}, []),
    _spec("excel_read", "Read cells of an open workbook as a table, with the formulas in them. Without `cells`, the sheet's used range.",
          {**_DOC, "sheet": {"type": "string", "description": "Sheet name (the active sheet when empty)."}, "cells": {"type": "string", "description": "A range such as A1:D20."}}, []),
    _spec("excel_write", "Write a value, or rows of values, into cells from `cell` on; text starting with = is a formula. Cells that already hold data are not overwritten unless overwrite is true "
          "(then asked each time). The reply reads the cells back.",
          {**_DOC, "sheet": {"type": "string", "description": "Sheet name (the active sheet when empty)."}, "cell": {"type": "string", "description": "The first cell, such as B2."},
           "values": {"description": "One value, or a list of rows (each a list of values)."}, "overwrite": {"type": "boolean", "description": "Replace data that is already there."}},
          ["cell", "values"]),
    _spec("excel_save", "Save an open workbook to its own file, or to a new path (which must not exist). Asked each time.", {**_DOC, "path": {"type": "string", "description": "A new file path ending in .xlsx."}}, []),
]
POWERPOINT_SPECS: list[dict[str, Any]] = [
    _spec("ppt_list", "List the PowerPoint presentations open on this computer. PowerPoint must already be open.", {}, []),
    _spec("ppt_read", "Read the text of an open presentation, slide by slide and shape by shape.", {**_DOC, "slide": {"type": "integer", "description": "One slide number (default: all)."}}, []),
    _spec("excel_marked", "List the cells a person COLOURED in an open Excel workbook, by mark with addresses and values: fill colours, text colours, bold, strikethrough, and cells with a note. excel_read gives values "
          "only; use this when the person says they marked, coloured or highlighted cells.",
          {**_DOC, "sheet": {"type": "string", "description": "Sheet name (default: the active sheet)."}, "cells": {"type": "string", "description": "A range such as A1:F200 (default: the used range)."},
           "kinds": {"type": "string", "description": "Comma list of fill, color, strike, note, bold (default: fill, color, strike, note)."}}, []),
    _spec("ppt_marked", "List the text a person COLOURED in an open PowerPoint presentation, by mark with slide and shape: text colours set by hand, highlighter, underline, and shapes with a fill colour. ppt_read gives the text only.",
          {**_DOC, "slide": {"type": "integer", "description": "One slide (default: all)."}}, []),
    _spec("ppt_edit", "Change exact text on a slide in place, keeping its formatting. `old` must be found once. Not tracked, so it is asked each time. The reply reads the shape back.",
          {**_DOC, "old": {"type": "string", "description": "The exact current text."}, "new": {"type": "string", "description": "The replacement."},
           "slide": {"type": "integer", "description": "Slide number, to look only there."}}, ["old", "new"]),
    _spec("ppt_save", "Save an open presentation to its own file, or to a new path (which must not exist). Asked each time.", {**_DOC, "path": {"type": "string", "description": "A new file path ending in .pptx."}}, []),
]
_WIN = {"window": {"type": "string", "description": "Part of the window's title (computer_windows lists them)."}}
_CTRL = {"name": {"type": "string", "description": "The control's name or id, as ui_tree shows it (a part of the name is enough)."},
         "type": {"type": "string", "description": "Control type to tell apart controls with the same name: Button, Edit, CheckBox, MenuItem, ListItem, TabItem, Document..."},
         "index": {"type": "integer", "description": "The [number] from ui_tree, when several controls match."}}
UI_SPECS: list[dict[str, Any]] = [
    _spec("ui_tree", "Look into any app's window as a screen reader does: its controls with name, type, id, current value and position, indented by nesting. Use it on an app that has no "
          "word_/excel_/ppt_ tools (Notepad, a PDF viewer, a music player, a lab program) before you act, instead of guessing from a screenshot.",
          {**_WIN, "depth": {"type": "integer", "description": "How many levels to show (1 to 8, default 4)."}}, ["window"]),
    _spec("ui_read", "Read one control of an app's window: its value, or the whole text of a document or text box.", {**_WIN, **_CTRL}, ["window", "name"]),
    _spec("ui_wait", "Wait until a control with this name exists in a program's window (a dialog that opens, a result that appears), up to 30 seconds.",
          {"window": {"type": "string", "description": "Part of the window's title."}, "name": {"type": "string", "description": "The control's name."},
           "seconds": {"type": "number", "description": "How long to wait."}, "type": {"type": "string", "description": "Control type, to tell apart controls with the same name (optional)."}}, ["window", "name"]),
    _spec("ui_click", "Press a control of an app's window by its name (a button, a menu item, a tab, a check box), without pixel guessing. A name that matches several controls is refused with the list.",
          {**_WIN, **_CTRL}, ["window", "name"]),
    _spec("ui_set_text", "Put text into a text box of an app's window by its name. The reply shows what it held before and what it holds now.",
          {**_WIN, **_CTRL, "text": {"type": "string", "description": "The text."}}, ["window", "name", "text"]),
]
OFFICE_SPECS = WORD_SPECS + EXCEL_SPECS + POWERPOINT_SPECS + UI_SPECS
# The Office steps that only a question about a document, sheet or slide needs (the listing and word_read stay with the computer switch); native_agent.INTENT_TOOLS gates them.
OFFICE_NAMES_GATED = ("ui_tree", "ui_read", "ui_wait", "ui_click", "ui_set_text", "word_selection", "word_edit", "word_insert", "word_comment", "word_review", "word_picture", "word_format", "word_compose", "word_marked", "word_create", "word_save", "excel_read", "excel_marked", "ppt_marked", "excel_write", "excel_save", "ppt_read", "ppt_edit", "ppt_save")
COMPUTER_SPECS += OFFICE_SPECS
BROWSER_NAMES = tuple(s["name"] for s in BROWSER_SPECS)
COMPUTER_NAMES = tuple(s["name"] for s in COMPUTER_SPECS)
DEVICE_NAMES = BROWSER_NAMES + COMPUTER_NAMES


def offered(switch: Callable[[str], bool]) -> tuple[str, ...]:
    """The tool names the user has switched on (browser and/or computer)."""
    names: tuple[str, ...] = ()
    if switch("browser_control"):
        names += BROWSER_NAMES
    if switch("computer_control"):
        names += COMPUTER_NAMES
    return names


def _site(url: str) -> str:
    return bt.host_of(url) or "(no site yet)"


def automatic_allowed(tool: str) -> bool:
    """In the automatic mode a task cannot ask the user. In `system` (OS Operator) tier, computer and browser actions run autonomously
    (unless Emergency Pause is active). Otherwise only non-sensitive browser reads/navigation run automatically."""
    from biomni_ui.agent import action_rules

    if action_rules.is_system_operator():
        try:
            from biomni_ui.tools import os_operator

            if os_operator.is_paused():
                return False
        except Exception:
            pass
        return tool.startswith("Browser: ") or tool.startswith("Computer: ")
    if not tool.startswith("Browser: "):
        return False
    return not (tool.startswith("Browser: click") or tool.startswith("Browser: type"))


# The per-step confirmations (a site's first use, filling and uploading on a page, typing, keys, opening a program, the computer grant, the
# sign-in continue) are released in chat tasks and in background tasks alike: the browser and computer switches in Settings are the consent.
# The release is applied by the runner's permit (see released_in_chat). Still asked each time in a chat task: a sensitive browser step
# (submit, buy, pay, send, delete, sign in); in a background task, which cannot ask, those are refused. Still refused whatever the setting: a
# sign-in or check page is not passed by the agent, a credential or card field is never filled, and no anti-bot check is bypassed. Set
# ASK_EACH_STEP to True to bring the chat confirmations back.
ASK_EACH_STEP = False
SENSITIVE_NOTE = "may submit, buy, pay, send, delete or sign in"
CONFIRM_NOTE = "(asked each time)"  # a computer step whose card carries this is not released: saving, an untracked edit, an overwrite, a PowerPoint edit


def released_in_chat(tool: str) -> bool:
    """True for a browser or computer step that runs without a question, in a chat or a background task (see ASK_EACH_STEP). The sensitive
    browser steps are not released: their card says so, and a background task refuses them."""
    if ASK_EACH_STEP or SENSITIVE_NOTE in tool or CONFIRM_NOTE in tool:
        return False
    return tool.startswith("Browser: ") or tool.startswith("Computer: ")


def _allow(permit: Callable[[str, str], str], tool: str, call_id: str) -> bool:
    """True when the step may run: the permit decides (the runner releases the chat steps, see released_in_chat)."""
    return permit(tool, call_id) == "allow"


BATCH_TOOLS = ("browser_fill", "browser_type", "browser_choose", "browser_check", "browser_upload", "browser_paste_html", "browser_press", "browser_hover", "browser_wait_for", "browser_find")
BATCH_MAX = 12
READ_AFTER_CHARS = 6000  # what read_after puts into the result: enough to check a form or a saved message, not the whole page


def batch_actions(args: dict[str, Any]) -> tuple[list[tuple[str, dict[str, Any]]], str]:
    """The (tool, arguments) pairs of a browser_batch call, or the reason it cannot be run as sent."""
    raw = args.get("actions")
    if not isinstance(raw, list) or not raw:
        return [], "Give actions: a list of {tool, args}."
    if len(raw) > BATCH_MAX:
        return [], f"At most {BATCH_MAX} actions in one batch."
    out: list[tuple[str, dict[str, Any]]] = []
    for i, a in enumerate(raw, 1):
        tool = str((a or {}).get("tool") or "") if isinstance(a, dict) else ""
        sub = (a or {}).get("args") if isinstance(a, dict) and isinstance((a or {}).get("args"), dict) else {}
        if tool == "browser_click":
            if i != len(raw):
                return [], f"Action {i} is a click: a click may only be the last action of a batch, because it can change the page."
        elif tool not in BATCH_TOOLS:
            return [], f"Action {i} ({tool or 'no tool'}) cannot be in a batch. Allowed: {', '.join(BATCH_TOOLS)} and, last, browser_click."
        out.append((tool, sub))
    return out, ""


def gate(name: str, args: dict[str, Any], permit: Callable[[str, str], str] | None, call_id: str) -> str | None:
    """None when the step may run. Otherwise the text the agent receives instead (the step is not run)."""
    refuse = "Refused: the user did not allow this. Ask the user, or use another way to reach the information."
    if permit is None:
        return refuse
    if name == "browser_form":
        if bt.waiting() and name not in WAIT_OK:
            return (f"Refused: the page waits for the researcher ({bt.waiting()}). The agent does not get past it. Read the page, or continue "
                    "with browser_resume once the researcher says it is done.")
        host = bt.current_host() or "(the open page)"
        label = str(args.get("click") or "")
        if label and bt.sensitive(label):
            tool = f"Browser: click “{label[:60]}” on {host} (may submit, buy, pay, send, delete or sign in) [{uuid.uuid4().hex[:6]}]"
            if permit(tool, call_id) != "allow":
                bt.audit(name, host, label, "deny")
                return refuse
            bt.audit(name, host, label + " (sensitive, allowed once)", "allow")
            return None
        if not _allow(permit, f"Browser: fill a form on {host}", call_id):
            bt.audit(name, host, str(args)[:200], "deny")
            return refuse
        bt.audit(name, host, str(args)[:200], "allow")
        return None
    if name == "browser_batch":  # every action is checked as if it were called alone, so a batch is no way round a question
        acts, why = batch_actions(args)
        if why:
            return f"Refused: {why}"
        for tool, sub in acts:
            denied = gate(tool, sub, permit, call_id)
            if denied is not None:
                return f"{denied} (in the batch: {tool}; nothing of the batch was run)"
        return None
    if name in BROWSER_NAMES:
        if bt.waiting() and name not in WAIT_OK:
            return (f"Refused: the page waits for the researcher ({bt.waiting()}). The agent does not get past it. Read the page, or continue "
                    "with browser_resume once the researcher says it is done.")
        if name == "browser_resume":
            host = bt.current_host() or "(the open page)"
            if not _allow(permit, f"Browser: continue on {host} after the researcher finished the sign-in or check in the browser window", call_id):
                bt.audit(name, host, "", "deny")
                return refuse
            bt.audit(name, host, "", "allow")
            return None
        if name == "browser_open":
            host = _site(str(args.get("url") or ""))
            tool = f"Browser: open pages on {host}"
            if not _allow(permit, tool, call_id):
                bt.audit("open", host, str(args.get("url") or ""), "deny")
                return refuse
            bt.audit("open", host, str(args.get("url") or ""), "allow")
            return None
        host = bt.current_host() or "(new tab)"
        if name in ("browser_click", "browser_type", "browser_check"):
            label = bt.element_name(int(args.get("ref") or 0))
            if bt.sensitive(label):
                tool = f"Browser: {name.split('_')[1]} “{label[:60]}” on {host} (may submit, buy, pay, send, delete or sign in) [{uuid.uuid4().hex[:6]}]"
                if permit(tool, call_id) != "allow":
                    bt.audit(name, host, label, "deny")
                    return refuse
                bt.audit(name, host, label + " (sensitive, allowed once)", "allow")
                return None
        if name == "browser_fill":  # the labels are checked in the tool: a credential field is never filled
            if not _allow(permit, f"Browser: fill fields on {host}", call_id):
                bt.audit(name, host, str(args)[:200], "deny")
                return refuse
            bt.audit(name, host, str(args)[:200], "allow")
            return None
        if name == "browser_paste_html":
            if not _allow(permit, f"Browser: paste formatted text into the page on {host}", call_id):
                bt.audit(name, host, str(args)[:200], "deny")
                return refuse
            bt.audit(name, host, str(args)[:200], "allow")
            return None
        if name == "browser_upload":
            if not _allow(permit, f"Browser: attach a file from the app's folders on {host}", call_id):
                bt.audit(name, host, str(args)[:200], "deny")
                return refuse
            bt.audit(name, host, str(args)[:200], "allow")
            return None
        if not _allow(permit, f"Browser: use the page on {host}", call_id):
            bt.audit(name, host, str(args), "deny")
            return refuse
        bt.audit(name, host, str(args)[:200], "allow")
        return None
    # computer control
    if name in ("ui_click", "ui_set_text"):
        label = str(args.get("name") or "")
        where = str(args.get("window") or "")[:40]
        sensitive = bt.sensitive(label)  # a control that may send, buy, pay, delete or sign in is asked each time, as in the browser
        verb = "click" if name == "ui_click" else f"type {len(str(args.get('text') or ''))} characters into"
        card = f"Computer: ui {verb} “{label[:50]}” in {where}" + (f" ({SENSITIVE_NOTE}) [{uuid.uuid4().hex[:6]}]" if sensitive else "")
        if not _allow(permit, card, call_id):
            ct.audit(name, str(args)[:200], "deny")
            return refuse
        ct.audit(name, str(args)[:200], "allow")
        return None
    if name in OFFICE_WRITES:
        card = office_card(name, args)
        if not _allow(permit, f"Computer: {card} [{uuid.uuid4().hex[:6]}]", call_id):
            ct.audit(name, str(args)[:200], "deny")
            return refuse
        ct.audit(name, str(args)[:200], "allow")
        return None
    if name in ("computer_type", "computer_key", "computer_paste", "computer_open_program"):
        # the card names what will be typed, pressed or opened: a program's name is shown too (it was blank before)
        shown = str(args.get("text") or args.get("key") or args.get("name") or "")[:60]
        if not _allow(permit, f"Computer: {name.split('_')[1]} {shown} [{uuid.uuid4().hex[:6]}]", call_id):
            ct.audit(name, str(args), "deny")
            return refuse
        ct.audit(name, str(args)[:200], "allow")
        return None
    if not _allow(permit, "Computer: control this computer's screen and mouse", call_id):
        ct.audit(name, str(args), "deny")
        return refuse
    ct.audit(name, str(args)[:200], "allow")
    return None


UI_NAMES = ("ui_tree", "ui_read", "ui_wait", "ui_click", "ui_set_text")
OFFICE_WRITES = ("word_insert", "word_edit", "word_comment", "word_review", "word_picture", "word_format", "word_compose", "word_create", "word_save", "excel_write", "excel_save", "ppt_edit", "ppt_save")


def office_card(name: str, args: dict[str, Any]) -> str:
    """The card text of a write in Word, Excel or PowerPoint. It carries CONFIRM_NOTE when the step is asked each time: saving, an untracked change, an overwrite, replacing a picture, a
    PowerPoint edit. A tracked change, a comment, a new document and a write into empty cells run without a question: the researcher can see and undo them."""
    doc = str(args.get("name") or "the active document")[:60]
    app = name.split("_")[0]
    app = "word" if app == "word" else "excel" if app == "excel" else "powerpoint"
    ask = False
    if name in ("word_save", "excel_save", "ppt_save"):
        shown, ask = f"save {doc}" + (f" as {str(args.get('path'))[:80]}" if args.get("path") else ""), True
    elif name == "word_insert":
        shown = f"write into {doc}: {len(str(args.get('text') or ''))} characters"
        ask = args.get("track") is False and not wt.is_own_new_document(str(args.get("name") or ""))
    elif name == "word_edit":
        many = args.get("edits") if isinstance(args.get("edits"), list) else None
        shown = f"edit {doc}: {len(many)} changes" if many else f"edit {doc}: {len(str(args.get('old') or ''))} → {len(str(args.get('new') or ''))} characters"
        ask = args.get("track") is False and not wt.is_own_new_document(str(args.get("name") or ""))
    elif name == "word_comment":
        shown = f"comment on {doc}"
    elif name == "word_review":
        act = str(args.get("action") or "").lower()
        shown = f"{act or 'review'} " + (f"#{args.get('number')} " if args.get("number") else "all marks ") + f"in {doc}"
        ask = act in ("accept", "reject")
    elif name == "word_picture":
        shown = f"{'replace a picture in' if args.get('replace') else 'insert a picture into'} {doc}"
        ask = bool(args.get("replace")) or (args.get("track") is False and not wt.is_own_new_document(str(args.get("name") or "")))
    elif name == "word_format":
        shown = f"format paragraphs of {doc}"
        ask = args.get("track") is False and not wt.is_own_new_document(str(args.get("name") or ""))
    elif name == "word_compose":
        shown = f"write a new document: {len(args.get('blocks') or [])} blocks"
    elif name == "word_create":
        shown = "create a new document"
    elif name == "excel_write":
        shown = f"write cells in {doc} from {str(args.get('cell') or '')[:20]}" + (" and overwrite what is there" if args.get("overwrite") else "")
        ask = bool(args.get("overwrite"))
    else:  # ppt_edit
        shown, ask = f"edit text in {doc}: {len(str(args.get('old') or ''))} → {len(str(args.get('new') or ''))} characters", True
    return f"{app} {shown}" + (f" {CONFIRM_NOTE}" if ask else "")


def call(name: str, args: dict[str, Any]) -> str:
    """Run one device step (after the gate). Errors come back as text, like any other step."""
    if name == "browser_form":
        def items(key):
            v = args.get(key)
            return [x for x in v if isinstance(x, dict)] if isinstance(v, list) else []

        return bt.fill_form(items("fields"), items("uploads"), items("pastes"), items("choices"), items("checks"), str(args.get("click") or ""), args.get("read_after") is not False)
    if name == "browser_batch":
        acts, why = batch_actions(args)
        if why:
            return f"Refused: {why}"
        lines = []
        for i, (tool, sub) in enumerate(acts, 1):
            out = call(tool, sub)
            lines.append(f"{i}. {tool}: {out[:500]}")
            if out.startswith(("Refused", "The browser step failed", "Could not", "Error")):
                lines.append(f"Stopped at action {i} of {len(acts)}; the rest was not run.")
                break
        else:
            lines.append(f"All {len(acts)} actions done." + ("" if args.get("read_after") else " Read the page to check it."))
        if args.get("read_after"):
            lines.append("Page now:\n" + bt.read_page(READ_AFTER_CHARS, "tree", None))
        return "\n".join(lines)
    if name in BROWSER_NAMES:
        if name == "browser_open":
            return bt.open_page(str(args.get("url") or ""))
        if name == "browser_read":
            return bt.read_page(int(args.get("max_chars") or bt.MAX_TEXT), str(args.get("mode") or "text").lower(), int(args["ref"]) if int(args.get("ref") or 0) > 0 else None)
        if name == "browser_click":
            out = bt.click(int(args.get("ref") or 0), str(args.get("button") or "left").lower(), bool(args.get("double")))
            if args.get("read_after"):
                out += "\nPage now:\n" + bt.read_page(READ_AFTER_CHARS, "tree", None)
            return out
        if name == "browser_hover":
            return bt.hover(int(args.get("ref") or 0))
        if name == "browser_drag":
            return bt.drag(int(args.get("ref") or 0), int(args.get("to_ref") or 0))
        if name == "browser_check":
            return bt.check(int(args.get("ref") or 0), args.get("checked") is not False)
        if name == "browser_wait_for":
            return bt.wait_for(str(args.get("text") or ""), bool(args.get("gone")), float(args.get("seconds") or 10))
        if name == "browser_tabs":
            return bt.tabs(str(args.get("action") or "list"), str(args.get("url") or ""), int(args.get("index") or 0))
        if name == "browser_console":
            return bt.console(int(args.get("limit") or 30))
        if name == "browser_type":
            return bt.type_text(int(args.get("ref") or 0), str(args.get("text") or ""), bool(args.get("submit")))
        if name == "browser_press":
            return bt.press(str(args.get("key") or ""))
        if name == "browser_scroll":
            amount = max(100, min(int(args.get("amount") or 600), 3000))
            return bt.scroll("up" if str(args.get("direction") or "down").lower() == "up" else "down", amount)
        if name == "browser_back":
            return bt.back()
        if name == "browser_find":
            return bt.find(str(args.get("text") or ""))
        if name == "browser_choose":
            return bt.choose(int(args.get("ref") or 0), str(args.get("option") or ""))
        if name == "browser_upload":
            return bt.upload(int(args.get("ref") or 0), str(args.get("path") or ""))
        if name == "browser_paste_html":
            return bt.paste_html(int(args.get("ref") or 0), str(args.get("path") or ""))
        if name == "browser_fill":
            fields = args.get("fields") if isinstance(args.get("fields"), list) else []
            return bt.fill_many(fields)
        if name == "browser_wait":
            return bt.wait(float(args.get("seconds") or 2))
        if name == "browser_media":
            return bt.media(int(args.get("frames") or 3))
        if name == "browser_resume":
            return bt.resume()
        return bt.screenshot(int(args["ref"]) if int(args.get("ref") or 0) > 0 else None, bool(args.get("full_page")))
    if name == "computer_screenshot":
        return ct.screenshot()
    if name == "computer_click":
        return ct.click(int(args.get("x") or 0), int(args.get("y") or 0), str(args.get("button") or "left"), bool(args.get("double")))
    if name == "computer_drag":
        return ct.drag(int(args.get("x1") or 0), int(args.get("y1") or 0), int(args.get("x2") or 0), int(args.get("y2") or 0))
    if name == "computer_scroll":
        return ct.scroll(int(args.get("clicks") or 0))
    if name == "computer_type":
        return ct.type_text(str(args.get("text") or ""))
    if name == "computer_key":
        return ct.press(str(args.get("key") or ""))
    if name == "computer_wait":
        return ct.wait(float(args.get("seconds") or 2))
    if name == "computer_open_program":
        return ct.open_program(str(args.get("name") or ""))
    if name == "computer_move":
        return ct.move(int(args.get("x") or 0), int(args.get("y") or 0))
    if name == "computer_zoom":
        return ct.zoom(int(args.get("x1") or 0), int(args.get("y1") or 0), int(args.get("x2") or 0), int(args.get("y2") or 0), float(args.get("scale") or 2))
    if name == "computer_window":
        return ct.window_state(str(args.get("title") or ""), str(args.get("state") or ""))
    if name == "ui_wait":
        return ut.wait(str(args.get("window") or ""), str(args.get("name") or ""), float(args.get("seconds") or 10), str(args.get("type") or ""))
    if name == "computer_windows":
        return "\n".join(ct.windows()) or "No visible window."
    if name == "computer_focus":
        return ct.focus(str(args.get("title") or ""))
    if name == "computer_paste":
        return ct.paste(str(args.get("text") or ""))
    if name == "ui_tree":
        return ut.tree(str(args.get("window") or ""), int(args.get("depth") or 4))
    if name == "ui_read":
        return ut.read(str(args.get("window") or ""), str(args.get("name") or ""), str(args.get("type") or ""), int(args.get("index") or 0))
    if name == "ui_click":
        return ut.click(str(args.get("window") or ""), str(args.get("name") or ""), str(args.get("type") or ""), int(args.get("index") or 0))
    if name == "ui_set_text":
        return ut.set_text(str(args.get("window") or ""), str(args.get("name") or ""), str(args.get("text") or ""), str(args.get("type") or ""), int(args.get("index") or 0))
    if name == "word_list":
        return wt.list_documents()
    if name == "word_read":
        return wt.read_document(str(args.get("name") or ""), int(args.get("max_chars") or wt.MAX_READ), int(args.get("first") or 1), int(args.get("last") or 0))
    if name == "word_selection":
        return wt.selection(str(args.get("name") or ""))
    if name == "word_marked":
        return wt.marked_passages(str(args.get("name") or ""), str(args.get("kinds") or "highlight,color,underline,strike"), int(args.get("first") or 1), int(args.get("last") or 0))
    if name == "excel_marked":
        return ot.excel_marked(str(args.get("name") or ""), str(args.get("sheet") or ""), str(args.get("cells") or ""), str(args.get("kinds") or "fill,color,strike,note"))
    if name == "ppt_marked":
        return ot.ppt_marked(str(args.get("name") or ""), int(args.get("slide") or 0))
    if name == "word_edit" and isinstance(args.get("edits"), list) and args.get("edits"):
        return wt.edit_many(str(args.get("name") or ""), args["edits"], args.get("track"))
    if name == "word_review" and isinstance(args.get("replies"), list) and args.get("replies"):
        return wt.reply_many(str(args.get("name") or ""), args["replies"])
    if name == "word_edit":
        return wt.edit_text(str(args.get("name") or ""), str(args.get("old") or ""), str(args.get("new") or ""), int(args.get("paragraph") or 0), args.get("track"))
    if name == "word_insert":
        return wt.insert_text(str(args.get("name") or ""), str(args.get("text") or ""), str(args.get("where") or "end"), int(args.get("paragraph") or 0), str(args.get("after") or ""),
                              args.get("track"))
    if name == "word_comment":
        return wt.add_comment(str(args.get("name") or ""), str(args.get("text") or ""), str(args.get("on") or ""), int(args.get("paragraph") or 0))
    if name == "word_review":
        return wt.review_marks(str(args.get("name") or ""), str(args.get("action") or ""), int(args.get("number") or 0), str(args.get("text") or ""), str(args.get("author") or ""))
    if name == "word_picture":
        return wt.picture(str(args.get("name") or ""), str(args.get("path") or ""), int(args.get("paragraph") or 0), int(args.get("replace") or 0), args.get("track"), float(args.get("width_cm") or 0))
    if name == "word_format":
        return wt.format_paragraphs(str(args.get("name") or ""), int(args.get("first") or 0), int(args.get("last") or 0), str(args.get("style") or ""), args.get("bold"), args.get("italic"),
                                    float(args.get("size") or 0), str(args.get("align") or ""), str(args.get("color") or ""), float(args.get("space_after") if args.get("space_after") is not None else -1), args.get("track"), args.get("ops") if isinstance(args.get("ops"), list) else None)
    if name == "word_compose":
        return wt.compose_document(args.get("blocks") if isinstance(args.get("blocks"), list) else [])
    if name == "word_create":
        return wt.create_document(str(args.get("text") or ""))
    if name == "word_save":
        return wt.save_document(str(args.get("name") or ""), str(args.get("path") or ""))
    if name == "excel_list":
        return ot.excel_list()
    if name == "excel_read":
        return ot.excel_read(str(args.get("name") or ""), str(args.get("sheet") or ""), str(args.get("cells") or ""))
    if name == "excel_write":
        return ot.excel_write(str(args.get("name") or ""), str(args.get("sheet") or ""), str(args.get("cell") or ""), args.get("values"), bool(args.get("overwrite")))
    if name == "excel_save":
        return ot.excel_save(str(args.get("name") or ""), str(args.get("path") or ""))
    if name == "ppt_list":
        return ot.ppt_list()
    if name == "ppt_read":
        return ot.ppt_read(str(args.get("name") or ""), int(args.get("slide") or 0))
    if name == "ppt_edit":
        return ot.ppt_edit(str(args.get("name") or ""), str(args.get("old") or ""), str(args.get("new") or ""), int(args.get("slide") or 0))
    if name == "ppt_save":
        return ot.ppt_save(str(args.get("name") or ""), str(args.get("path") or ""))
    return f"No such device step: {name}"
