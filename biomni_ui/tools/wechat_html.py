"""A Markdown article as the HTML a WeChat official account editor takes when it is pasted.

The editor of mp.weixin.qq.com keeps the formatting of pasted rich text only when the styles are inline (it drops stylesheets and classes). This turns Markdown into plain HTML with the
styles written on each element, in a few restrained themes, so the agent can write the article in Markdown, convert it, put it on the clipboard (clipboard.py) and paste it into the editor.

    python -m biomni_ui.tools.wechat_html article.md [--theme plain|green|blue] [-o article.html]

Images that are local files are left as `<img>` with their file name: the editor cannot take a local path from a paste, so the agent uploads each picture in the editor at the place the
`[picture: name]` note stands (the converter leaves that note in the text).
"""

from __future__ import annotations

import argparse
import html
import re
import sys
from pathlib import Path

THEMES = {
    "plain": {"accent": "#333333", "quote_bg": "#f7f7f7", "quote_bar": "#cccccc"},
    "green": {"accent": "#07c160", "quote_bg": "#f1faf5", "quote_bar": "#07c160"},
    "blue": {"accent": "#1e6fd9", "quote_bg": "#f1f6fd", "quote_bar": "#1e6fd9"},
}
BODY = "font-size:16px;line-height:1.75;color:#3f3f3f;letter-spacing:0.5px;"


def _inline(text: str, theme: dict[str, str]) -> str:
    out = html.escape(text, quote=False)
    out = re.sub(r"\*\*(.+?)\*\*", rf'<strong style="color:{theme["accent"]};">\1</strong>', out)
    out = re.sub(r"(?<!\*)\*(?!\*)(.+?)(?<!\*)\*(?!\*)", r"<em>\1</em>", out)
    out = re.sub(r"`([^`]+)`", r'<code style="background:#f3f3f3;padding:1px 4px;border-radius:3px;font-size:14px;">\1</code>', out)
    out = re.sub(r"!\[([^\]]*)\]\(([^)]+)\)", lambda m: f'<span style="color:#999;">[picture: {m.group(1) or Path(m.group(2)).name}]</span>', out)
    out = re.sub(r"\[([^\]]+)\]\((https?://[^)\s]+)\)", rf'<a href="\2" style="color:{theme["accent"]};text-decoration:none;">\1</a>', out)
    return out


def convert(markdown_text: str, theme: str = "green") -> str:
    """Inline-styled HTML for the article. Headings `#` (title, left to the title field of the editor, so it is not in the body), `##` and `###`, paragraphs, bold, italic, code, links, lists,
    quotes and rules."""
    t = THEMES.get(theme, THEMES["green"])
    lines = markdown_text.replace("\r\n", "\n").split("\n")
    parts: list[str] = []
    para: list[str] = []
    items: list[tuple[str, str]] = []  # (kind, text) of the list being read
    quote: list[str] = []

    def flush_para() -> None:
        if para:
            parts.append(f'<p style="margin:0 0 1.2em;{BODY}">{_inline(" ".join(para), t)}</p>')
            para.clear()

    def flush_list() -> None:
        if items:
            tag = "ol" if items[0][0] == "ol" else "ul"
            lis = "".join(f'<li style="margin:0.3em 0;{BODY}">{_inline(x, t)}</li>' for _, x in items)
            parts.append(f'<{tag} style="margin:0 0 1.2em;padding-left:1.4em;">{lis}</{tag}>')
            items.clear()

    def flush_quote() -> None:
        if quote:
            parts.append(f'<blockquote style="margin:0 0 1.2em;padding:0.6em 1em;background:{t["quote_bg"]};border-left:4px solid {t["quote_bar"]};{BODY}">{_inline(" ".join(quote), t)}</blockquote>')
            quote.clear()

    def flush_all() -> None:
        flush_para()
        flush_list()
        flush_quote()

    for raw in lines:
        line = raw.rstrip()
        if not line.strip():
            flush_all()
            continue
        m = re.match(r"^(#{1,3})\s+(.*)$", line)
        if m:
            flush_all()
            level = len(m.group(1))
            if level == 1:
                continue  # the title goes into the title field of the editor
            size = "20px" if level == 2 else "17px"
            parts.append(f'<h{level} style="margin:1.6em 0 0.8em;font-size:{size};font-weight:bold;color:{t["accent"]};border-left:4px solid {t["accent"]};padding-left:0.6em;">{_inline(m.group(2), t)}</h{level}>')
            continue
        if re.match(r"^\s*([-*_])\1{2,}\s*$", line):
            flush_all()
            parts.append('<hr style="border:none;border-top:1px solid #e5e5e5;margin:1.6em 0;">')
            continue
        m = re.match(r"^\s*>\s?(.*)$", line)
        if m:
            flush_para()
            flush_list()
            quote.append(m.group(1))
            continue
        m = re.match(r"^\s*([-*+])\s+(.*)$", line) or None
        if m:
            flush_para()
            flush_quote()
            items.append(("ul", m.group(2)))
            continue
        m = re.match(r"^\s*(\d+)[.)]\s+(.*)$", line)
        if m:
            flush_para()
            flush_quote()
            items.append(("ol", m.group(2)))
            continue
        flush_list()
        flush_quote()
        para.append(line.strip())
    flush_all()
    return f'<section style="{BODY}">' + "".join(parts) + "</section>"


def title_of(markdown_text: str) -> str:
    """The first `# ` heading: the title for the editor's title field."""
    m = re.search(r"^#\s+(.+)$", markdown_text, re.M)
    return m.group(1).strip() if m else ""


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("markdown", help="the article, a Markdown file")
    ap.add_argument("--theme", default="green", choices=sorted(THEMES))
    ap.add_argument("-o", "--out", default="", help="write the HTML here (default: next to the article)")
    args = ap.parse_args(argv)
    src = Path(args.markdown)
    text = src.read_text(encoding="utf-8")
    out = Path(args.out) if args.out else src.with_suffix(".html")
    out.write_text(convert(text, args.theme), encoding="utf-8")
    chars = len("".join(text.split()))
    print(f"HTML written: {out}\nTitle: {title_of(text)}\nCharacters of text: {chars}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
