---
title: Operate a program on this computer (any Windows app)
description: Start a program and work in it the way a person would: find its window, read its controls, click and type by control name, check the result on screen, and stop at anything that sends, pays, deletes or needs a sign-in
category: Office
when_to_use: The user asks to do something in a program on their computer: open it and do a task in it, fill a form in a desktop app, export or print from it, play or control media, or use an app that has no connector or file tool
avoid: Programs the user did not name. Anything that signs in, pays, sends a message, deletes or installs (ask first, every time). Word, Excel and PowerPoint documents that are open (use the word_*, excel_* and ppt_* tools: they edit in place and keep the changes visible). Web pages (use the browser tools)
uses: local_app, computer_open_program, computer_windows, computer_focus, ui_tree, ui_read, ui_click, ui_set_text, computer_screenshot, look_at_image, computer_key, computer_paste, ask_user
chain: Upstream: the person's request and the program being installed (Resources → Programs on this computer lists what is known and what is mounted on the project). Downstream: the person checks the result in the program
---
## How to do it
1. **Know what is there.** The programs known on this computer, and which this project may start, are in Resources → Programs on this computer. If the program is mounted, `local_app` can start it (and, for a media player, play something). Otherwise start it with `computer_open_program` (a name such as Word, Excel, WPS, Notepad). If a program is not mounted and not found, say so and tell the person where to add it.
2. **Find its window**: `computer_windows` lists the visible windows; `computer_focus` brings the right one to the front. Do this before typing: keyboard input goes to the window in front.
3. **Read before you act.** `ui_tree` shows the controls of the window as a screen reader does (name, type, value); `ui_read` reads one control or a whole document or text box. Prefer these to screenshots: they give exact names. Take a screenshot (`computer_screenshot` then `look_at_image`) only when the controls are not named (a game, a canvas, a custom-drawn window).
4. **Act by name, one step at a time.** `ui_click` presses a button, menu item, tab or check box by its name; `ui_set_text` puts text into a text box by its name and says what it held before. Use `computer_key` for shortcuts (ctrl+s, ctrl+p, enter, esc) and `computer_paste` for text with Chinese or other non-ASCII characters (it goes through the clipboard: say that it replaces what the clipboard held). Coordinates (`computer_click`) are the last resort, and only after a fresh screenshot.
5. **Check after each step** that the window changed as expected (read it again). A dialog that appeared (a save prompt, a warning, a permission) is read to the person, not dismissed.
6. **Stop and ask** (`ask_user`) before anything that sends, pays, deletes, overwrites, installs, signs in, grants a permission, or cannot be undone. The system also asks for these each time. A password, a code or a card number is for the person to type.
7. **Finish by saying** what you did in the program, what state it is in now (open, saved or not), and anything you left for the person. Do not close the program or save unless asked.

## Cautions
- If the computer switch (Settings → Computer control) is off, the screen and window tools are not available: tell the person and wait.
- A program that does not answer: wait once (`computer_wait`), look again, then report instead of clicking around.
- Do not read or copy private content on screen (messages, other people's documents) beyond what the task needs.
