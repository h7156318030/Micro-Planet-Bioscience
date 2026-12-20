"""Reactive Marimo `.py` notebook exporter (M8)."""

from __future__ import annotations

import ast
import textwrap
from typing import Any


def _indent(code: str, spaces: int = 4) -> str:
    return textwrap.indent(code.strip() or "pass", " " * spaces)


def build_marimo_notebook(title: str, cells: list[dict[str, Any]]) -> str:
    """Convert markdown/python step dicts into a valid reactive Marimo notebook."""
    safe_title = (title or "Micro-Planet Research Notebook").replace('"', "'")
    lines = [
        "import marimo",
        "",
        f'__generated_with = "micro-planet-bioscience-0.2.1"',
        "app = marimo.App()",
        "",
        "",
        "@app.cell",
        "def _():",
        "    import marimo as mo",
        f'    mo.md("# {safe_title}")',
        "    return (mo,)",
        "",
    ]
    for cell in cells:
        kind = str(cell.get("kind") or "code").lower()
        body = str(cell.get("content") or "").strip()
        if not body:
            continue
        lines.append("")
        lines.append("@app.cell")
        if kind == "markdown":
            lines.append("def _(mo):")
            esc = body.replace("\\", "\\\\").replace('"""', '\\"\\"\\"')
            lines.append(f'    mo.md("""\n{esc}\n    """)')
            lines.append("    return")
        else:
            lines.append("def _():")
            lines.append(_indent(body, 4))
            lines.append("    return")
        lines.append("")
    lines.append("")
    lines.append('if __name__ == "__main__":')
    lines.append("    app.run()")
    lines.append("")
    src = "\n".join(lines)
    ast.parse(src)  # guarantee syntactically valid Python
    return src
