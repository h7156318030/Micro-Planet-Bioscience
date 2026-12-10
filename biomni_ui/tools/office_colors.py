"""Names for the colours Office stores as numbers, so that "the sentences I marked in red" can be told from "the ones in yellow".

Word, Excel and PowerPoint keep a colour as one integer: red + 256 × green + 65536 × blue (BGR). Word's highlighter is a number from a list of 16. A model that only reads the text of a
document cannot see either; these functions turn them into words ("yellow highlight", "red #FF0000") the agent can use and the person recognises.
"""

from __future__ import annotations

import colorsys

UNDEFINED = 9999999  # Word: the range holds more than one value (mixed formatting)
AUTO = -16777216  # Word: automatic text colour
HIGHLIGHT = {1: "black", 2: "blue", 3: "turquoise", 4: "bright green", 5: "pink", 6: "red", 7: "yellow", 8: "white", 9: "dark blue", 10: "teal", 11: "green", 12: "violet",
             13: "dark red", 14: "dark yellow", 15: "gray 50%", 16: "gray 25%"}
HIGHLIGHT_BY_NAME = {v: k for k, v in HIGHLIGHT.items()} | {"light blue": 3, "cyan": 3, "orange": 14, "purple": 12, "gray": 15, "grey": 15}


def highlight_name(index: int) -> str:
    return HIGHLIGHT.get(int(index), f"highlight {int(index)}")


def rgb_parts(bgr: int) -> tuple[int, int, int]:
    v = int(bgr) & 0xFFFFFF
    return v & 255, (v >> 8) & 255, (v >> 16) & 255


def color_word(r: int, g: int, b: int) -> str:
    """A plain name for a colour: red, dark red, orange, yellow, green, cyan, blue, purple, pink, gray, black, white."""
    h, s, v = colorsys.rgb_to_hsv(r / 255, g / 255, b / 255)
    if v < 0.2:
        return "black"
    if s < 0.15:
        return "white" if v > 0.85 else "gray"
    deg = h * 360
    name = ("red" if deg < 15 or deg >= 345 else "orange" if deg < 40 else "yellow" if deg < 65 else "green" if deg < 170 else "cyan" if deg < 200
            else "blue" if deg < 255 else "purple" if deg < 290 else "pink")
    return ("dark " + name) if v < 0.55 and name not in ("orange", "yellow") else name


def rgb_name(bgr: int) -> str:
    r, g, b = rgb_parts(bgr)
    return f"{color_word(r, g, b)} #{r:02X}{g:02X}{b:02X}"


def is_default_text_color(bgr: int) -> bool:
    """Automatic or plain black text is not a mark."""
    return int(bgr) in (AUTO, 0) or (int(bgr) & 0xFFFFFF) == 0
