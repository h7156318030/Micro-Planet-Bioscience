"""Desktop mode: child programs do not open console windows.

The desktop application starts without a console (pythonw). On Windows, a console program started from such a process gets a console window of
its own, so every command the agent runs would flash a black cmd window. When the desktop launcher sets BIOMNI_DESKTOP=1, every process
started from Python is created with CREATE_NO_WINDOW. Nothing changes when the variable is not set (the development server and the tests).
"""

import os
import subprocess


def install() -> None:
    if os.name != "nt" or os.environ.get("BIOMNI_DESKTOP") != "1":
        return
    if getattr(subprocess.Popen, "_biomni_no_console", False):
        return
    original_init = subprocess.Popen.__init__

    def __init__(self, *args, **kwargs):  # noqa: N807 (replaces Popen.__init__)
        kwargs["creationflags"] = (kwargs.get("creationflags") or 0) | subprocess.CREATE_NO_WINDOW
        original_init(self, *args, **kwargs)

    subprocess.Popen.__init__ = __init__
    subprocess.Popen._biomni_no_console = True


install()
