"""The process behind the `python` tool: one long-lived interpreter whose variables and imports survive from step to step.

Started by `biomni_ui.tools.pykernel`. Protocol: one JSON object per line on stdin ({"id", "code"}) and on stdout ({"id", "out", "err",
"secs"}); whatever the code prints is captured, so it can never corrupt the protocol. The heavy libraries are imported in a
background thread right after start, so the first real step does not pay for them. When the parent goes away the pipe closes
and the process ends.
"""

from __future__ import annotations

import ast
import contextlib
import importlib
import io
import json
import os
import sys
import threading
import time
import traceback

ROOT = os.environ.get("BIOMNI_KERNEL_ROOT") or os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)
_USER_PKGS = os.path.join(ROOT, "ui_data", "packages")
if os.path.isdir(_USER_PKGS) and _USER_PKGS not in sys.path:
    sys.path.insert(0, _USER_PKGS)
_USER_BIN = os.path.join(ROOT, "ui_data", "tools_bin")
if os.path.isdir(_USER_BIN):
    os.environ["PATH"] = _USER_BIN + os.pathsep + os.environ.get("PATH", "")
sys.path.append(os.path.join(ROOT, "biomni_ui", "skills", "importable"))  # biomni_plugin_<id>: the capability tools, importable here as inside the app

PRELOAD = ("numpy", "pandas", "matplotlib.pyplot", "scipy.stats", "biomni_ui.lit", "biomni_ui.web", "biomni_ui.dbtools", "biomni_ui.report",
           "biomni.tool.database", "biomni.tool.genomics", "biomni.tool.pharmacology")
G: dict = {"__name__": "__main__"}


def _bind_model() -> None:
    """The stock `query_*` tools ask a model to turn a question into a request; point them at ours (the same binding the app process has)."""
    try:
        from biomni_ui.models import chatgpt_api
        from biomni_ui.agent import fast_tools

        fast_tools.route_tool_llm(lambda: chatgpt_api.ChatCodexAPI(reasoning_effort="medium"))
    except Exception:
        pass


def find_tools(query: str, limit: int = 8) -> None:
    """List the specialist tools that match English keywords, with import path and parameters."""
    from biomni_ui.tools import biomni_tools

    print(biomni_tools.find_tools(query, limit))


G["find_tools"] = find_tools
try:
    from biomni_ui.tools import mpb_sdk as _mpb_sdk
    from biomni_ui.tools import fast_connectors as _fc
    from biomni_ui.papers import section_reader as _sr
    from biomni_ui.papers import screening as _scr

    G["mpb"] = _mpb_sdk
    sys.modules["mpb"] = _mpb_sdk  # allow both `mpb.parallel(...)` and `import mpb`
    G["call_connector"] = _fc.call_connector
    G["expand_citations"] = _fc.expand_citations
    G["verify_dois"] = _fc.verify_dois
    G["pdf_outline"] = _sr.pdf_outline
    G["pdf_read_section"] = _sr.pdf_read_section
    G["screen_papers"] = _scr.screen_papers
except Exception:
    pass


# --- v0.2.1 Kernel-side Output Budget, PNG Canvas OOM Guard & PEP 578 Runtime Protection ---
MAX_STEP_OUTPUT_CHARS = 128_000
MAX_PNG_PIXELS = 16_000_000  # 4000x4000 px hard cap prevents matplotlib OOM crashes


class _BudgetTextIO(io.StringIO):
    """Caps stdout/stderr inside the kernel before IPC so runaway `print(df)` never floods memory or context."""

    def __init__(self, limit: int = MAX_STEP_OUTPUT_CHARS) -> None:
        super().__init__()
        self._limit = limit
        self._written = 0
        self._truncated = False

    def write(self, s: str) -> int:
        if not s:
            return 0
        n = len(s)
        if self._written >= self._limit:
            self._truncated = True
            return n
        rem = self._limit - self._written
        if n > rem:
            super().write(s[:rem])
            self._written = self._limit
            self._truncated = True
            return n
        self._written += n
        return super().write(s)

    def finalize(self) -> str:
        val = self.getvalue()
        if self._truncated:
            val += f"\n…[kernel output budget reached ({self._limit} chars); write full data to a file instead of printing everything]"
        return val


def _install_png_canvas_guard() -> None:
    try:
        import matplotlib.figure as _mfig

        orig_savefig = _mfig.Figure.savefig

        def _guarded_savefig(self, *args, **kwargs):
            dpi = float(kwargs.get("dpi") or self.get_dpi() or 100.0)
            w, h = self.get_size_inches()
            if w * dpi * h * dpi > MAX_PNG_PIXELS:
                raise ValueError(
                    f"Figure canvas too large ({int(w * dpi)}x{int(h * dpi)} px > {MAX_PNG_PIXELS} px limit). "
                    "Reduce figsize or dpi (e.g. dpi=300, figsize=(8, 6))."
                )
            return orig_savefig(self, *args, **kwargs)

        _mfig.Figure.savefig = _guarded_savefig  # type: ignore[assignment]
    except Exception:
        pass


def _install_runtime_audit_guard() -> None:
    """PEP 578 audit hook blocking accidental writes/deletes to the app's own core source/runtime directories."""
    protected = tuple(
        os.path.normcase(os.path.abspath(p))
        for p in (os.path.join(ROOT, "biomni_ui"), os.path.join(os.path.dirname(ROOT), "runtime"))
        if os.path.isdir(p)
    )
    if not protected:
        return

    def _audit(event: str, args: tuple) -> None:
        if event == "open" and len(args) >= 2:
            path, mode = args[0], args[1]
            if isinstance(path, (str, os.PathLike)) and isinstance(mode, str) and any(m in mode for m in ("w", "a", "x", "+")):
                norm = os.path.normcase(os.path.abspath(os.fspath(path)))
                if any(norm.startswith(p + os.sep) for p in protected):
                    raise PermissionError(f"Blocked write to protected app runtime path: {path}")
        elif event in ("os.remove", "os.unlink", "os.rmdir") and args:
            path = args[0]
            if isinstance(path, (str, os.PathLike)):
                norm = os.path.normcase(os.path.abspath(os.fspath(path)))
                if any(norm.startswith(p + os.sep) for p in protected):
                    raise PermissionError(f"Blocked delete on protected app runtime path: {path}")

    try:
        sys.addaudithook(_audit)
    except Exception:
        pass


def _preload() -> None:
    for name in PRELOAD:
        try:
            importlib.import_module(name)
        except Exception:
            pass
    _bind_model()


def _run(code: str) -> None:
    tree = ast.parse(code, mode="exec")
    last = ast.Expression(tree.body.pop().value) if tree.body and isinstance(tree.body[-1], ast.Expr) else None
    exec(compile(tree, "<step>", "exec"), G)
    if last is not None:
        value = eval(compile(last, "<step>", "eval"), G)
        if value is not None:
            print(repr(value))


def _variables() -> list[dict]:
    """What the session holds (P1-2): name, type and size of each variable. Modules, functions and classes are left out; so are names that start with _."""
    import types

    rows = []
    for name, value in list(G.items()):
        if name.startswith("_") or isinstance(value, (types.ModuleType, types.FunctionType, types.BuiltinFunctionType, type)):
            continue
        try:
            shape = getattr(value, "shape", None)
            size = "x".join(str(n) for n in shape) if shape is not None and not callable(shape) else (str(len(value)) if hasattr(value, "__len__") else "")
        except Exception:
            size = ""
        rows.append({"name": name, "type": type(value).__name__, "size": size})
        if len(rows) >= 200:
            break
    return sorted(rows, key=lambda r: r["name"])


_LAST_PKG_MTIME: float = -1.0
_LAST_TOOLS_MTIME: float = -1.0


def _maybe_hot_reload_user_dirs() -> None:
    """Hot-reload newly installed ui_data/packages and authored ui_data/custom_tools without restarting."""
    global _LAST_PKG_MTIME, _LAST_TOOLS_MTIME
    try:
        if os.path.isdir(_USER_PKGS):
            mt = os.path.getmtime(_USER_PKGS)
            if mt != _LAST_PKG_MTIME:
                _LAST_PKG_MTIME = mt
                if _USER_PKGS not in sys.path:
                    sys.path.insert(0, _USER_PKGS)
                importlib.invalidate_caches()
    except OSError:
        pass
    try:
        custom_dir = os.path.join(ROOT, "ui_data", "custom_tools")
        if os.path.isdir(custom_dir):
            mt = os.path.getmtime(custom_dir)
            if mt != _LAST_TOOLS_MTIME:
                _LAST_TOOLS_MTIME = mt
                sdk = G.get("mpb")
                if sdk is not None and hasattr(sdk, "load_custom_tools"):
                    sdk.load_custom_tools()
    except Exception:
        pass


def main() -> None:
    proto = sys.stdout
    os.chdir(os.environ.get("BIOMNI_KERNEL_CWD") or ROOT)
    try:
        from biomni_ui.core import network_policy  # P1-4: the allowlist handed over at start (nothing happens when the mode is off)

        network_policy.install()
    except Exception:
        pass
    threading.Thread(target=_preload, daemon=True).start()
    _install_png_canvas_guard()
    _install_runtime_audit_guard()
    proto.write(json.dumps({"ready": True}) + "\n")
    proto.flush()
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            req = json.loads(line)
        except ValueError:
            continue
        if req.get("chdir"):
            try:
                os.chdir(str(req["chdir"]))
                if req.get("session"):
                    os.environ["BIOMNI_KERNEL_SESSION"] = str(req["session"])
                proto.write(json.dumps({"id": req.get("id"), "out": "ok", "err": ""}) + "\n")
            except OSError as e:
                proto.write(json.dumps({"id": req.get("id"), "out": "", "err": str(e)}) + "\n")
            proto.flush()
            continue
        if req.get("vars"):  # a request for the variable list, not for code
            proto.write(json.dumps({"id": req.get("id"), "out": "", "err": "", "vars": _variables()}, ensure_ascii=False) + "\n")
            proto.flush()
            continue
        out, err = _BudgetTextIO(), _BudgetTextIO(32_000)
        t0 = time.time()
        error = ""
        try:
            _maybe_hot_reload_user_dirs()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                _run(str(req.get("code") or ""))
        except SystemExit:
            error = "The code called exit(); it was ignored."
        except BaseException as e:  # a failing step is reported to the model, which fixes it; the session stays alive
            tb = e.__traceback__
            while tb is not None and tb.tb_frame.f_code.co_filename != "<step>":  # show the step's own lines, not this file's
                tb = tb.tb_next
            error = "".join(traceback.format_exception(type(e), e, tb or e.__traceback__)).strip()
        err_text = err.finalize()
        proto.write(json.dumps({"id": req.get("id"), "out": out.finalize(), "err": (err_text + ("\n" + error if error else "")).strip(),
                                "secs": round(time.time() - t0, 2)}, ensure_ascii=False) + "\n")
        proto.flush()


if __name__ == "__main__":
    main()
