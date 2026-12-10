"""Put rich text on the Windows clipboard, so it can be pasted (Ctrl+V) into an editor that takes formatted text, such as the article editor of a WeChat official account.

    python -m biomni_ui.tools.clipboard html article.html     # HTML (and its plain text) on the clipboard
    python -m biomni_ui.tools.clipboard text "some text"      # plain text
    python -m biomni_ui.tools.clipboard show                  # what the clipboard holds now (the first 300 characters)

The clipboard is the person's own: this replaces what it held, so the agent says so when it uses it. Nothing here reads the clipboard for any other purpose.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

CF_HTML_NAME = "HTML Format"


def cf_html(fragment: str) -> bytes:
    """The clipboard's HTML format: a header with byte offsets, then the HTML with the start and end marks of the fragment."""
    start_marker, end_marker = "<!--StartFragment-->", "<!--EndFragment-->"
    body = f"<html><body>{start_marker}{fragment}{end_marker}</body></html>"
    header = "Version:0.9\r\nStartHTML:{:010d}\r\nEndHTML:{:010d}\r\nStartFragment:{:010d}\r\nEndFragment:{:010d}\r\n"
    blank = header.format(0, 0, 0, 0)
    start_html = len(blank.encode("utf-8"))
    data = body.encode("utf-8")
    start_fragment = start_html + len(body[: body.index(start_marker) + len(start_marker)].encode("utf-8"))
    end_fragment = start_html + len(body[: body.index(end_marker)].encode("utf-8"))
    return (header.format(start_html, start_html + len(data), start_fragment, end_fragment)).encode("utf-8") + data


def plain_of(fragment: str) -> str:
    text = re.sub(r"</(p|h\d|li|blockquote|section)>", "\n", fragment)
    text = re.sub(r"<[^>]+>", "", text)
    return re.sub(r"\n{3,}", "\n\n", text).replace("&nbsp;", " ").replace("&lt;", "<").replace("&gt;", ">").replace("&amp;", "&").strip()


def _open() -> None:
    """Open the clipboard, trying a few times: another program (a clipboard manager, remote desktop) often holds it for a moment, and Windows answers 'access denied' meanwhile."""
    import time

    import win32clipboard

    for attempt in range(12):
        try:
            win32clipboard.OpenClipboard()
            return
        except Exception:  # noqa: BLE001
            if attempt == 11:
                raise
            time.sleep(0.1)


def set_html(fragment: str) -> str:
    import win32clipboard

    _open()
    try:
        win32clipboard.EmptyClipboard()
        win32clipboard.SetClipboardData(win32clipboard.RegisterClipboardFormat(CF_HTML_NAME), cf_html(fragment))
        win32clipboard.SetClipboardData(win32clipboard.CF_UNICODETEXT, plain_of(fragment))
    finally:
        win32clipboard.CloseClipboard()
    return f"HTML on the clipboard ({len(fragment)} characters): paste it with Ctrl+V in the editor."


def set_text(text: str) -> str:
    import win32clipboard

    _open()
    try:
        win32clipboard.EmptyClipboard()
        win32clipboard.SetClipboardData(win32clipboard.CF_UNICODETEXT, text)
    finally:
        win32clipboard.CloseClipboard()
    return f"Text on the clipboard ({len(text)} characters)."


def show() -> str:
    import win32clipboard

    _open()
    try:
        fmt = win32clipboard.RegisterClipboardFormat(CF_HTML_NAME)
        has_html = bool(win32clipboard.IsClipboardFormatAvailable(fmt))
        text = win32clipboard.GetClipboardData(win32clipboard.CF_UNICODETEXT) if win32clipboard.IsClipboardFormatAvailable(win32clipboard.CF_UNICODETEXT) else ""
    finally:
        win32clipboard.CloseClipboard()
    return f"HTML: {'yes' if has_html else 'no'}; text: {text[:300]!r}"


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if sys.platform != "win32":
        print("The clipboard helper works on Windows only.")
        return 1
    if len(args) == 2 and args[0] == "html":
        print(set_html(Path(args[1]).read_text(encoding="utf-8")))
    elif len(args) == 2 and args[0] == "text":
        print(set_text(args[1]))
    elif args == ["show"]:
        print(show())
    else:
        print(__doc__)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
