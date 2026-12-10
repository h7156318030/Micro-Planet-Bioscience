"""Biomni-Desk's own package.

Console output is UTF-8. On Windows the default console encoding is often cp1252, and the agent prints
characters such as an emoji at start-up (biomni/agent/a1.py); with cp1252 that raised UnicodeEncodeError and the
agent never started. start.bat sets PYTHONIOENCODING, but a launch from any other shell did not, so the fix lives
here, where every entry point (the server, the tests and the CLI) imports it first.
"""

import sys

from biomni_ui import no_console  # noqa: F401 (desktop mode: no console windows for child programs)

for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, ValueError):  # not a text stream (for example a captured stream in a test): leave it alone
        pass
