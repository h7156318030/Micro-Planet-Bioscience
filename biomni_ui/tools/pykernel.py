"""Client side of the persistent code sessions (the `python` and `r` tools): spawn, run a step with a timeout, keep one per conversation and language.

The official app keeps a Jupyter kernel per task; a fresh `python - <<EOF` per step re-imports pandas / the Biomni tool modules
every time (5-6 s each in our measurements). Here the first step starts the interpreter and every later step reuses its imports
and variables. A step that runs too long, or a cancelled task, kills that interpreter; the next step starts a fresh one and the
reply says the variables are gone.

P1-2: the sessions are independent. A conversation can hold a Python session and an R session at the same time; a timeout, a
cancel or a crash in one leaves the other (and its variables) alone. `variables()` lists what a session holds. The R session is
rkernel_server.R, which needs Rscript and nothing else (no IRkernel, no package in the researcher's R library). The Python session
speaks its own line protocol (pykernel_server.py) rather than the Jupyter message protocol: Jupyter would add pyzmq, jupyter_client
and ipykernel, and R would need IRkernel installed into the researcher's R library, for features this client already provides.
"""

from __future__ import annotations

import atexit
import json
import os
import queue
import re
import shutil
import subprocess
import tempfile
import threading
import time
from pathlib import Path
from typing import Callable

from biomni_ui.core import interpreters

SERVER = Path(__file__).resolve().parent / "pykernel_server.py"
R_SERVER = Path(__file__).resolve().parent / "rkernel_server.R"
OUTPUT_HEAD, OUTPUT_TAIL = 20000, 10000
MAX_KERNELS = 6
IDLE_SECONDS = 30 * 60
LANGUAGES = ("python", "r")
LABEL = {"python": "Python", "r": "R"}


_RSCRIPT_SEEN: tuple[float, str | None] = (0.0, None)  # (when it was looked up, the answer): the tool list asks often, the disk is searched at most every 30 seconds


def find_rscript() -> str | None:
    """Rscript for the R session: BIOMNI_RSCRIPT, the PATH, then the newest R installed under Program Files (the installer does not add it to the PATH)."""
    global _RSCRIPT_SEEN
    when, answer = _RSCRIPT_SEEN
    if time.time() - when < 30 and not os.environ.get("BIOMNI_RSCRIPT"):
        return answer
    answer = _search_rscript()
    _RSCRIPT_SEEN = (time.time(), answer)
    return answer


def _search_rscript() -> str | None:
    chosen = os.environ.get("BIOMNI_RSCRIPT")
    if chosen and Path(chosen).is_file():
        return chosen
    found = shutil.which("Rscript")
    if found:
        return found
    candidates: list[tuple[tuple[int, ...], Path]] = []
    for base in {os.environ.get("ProgramFiles"), os.environ.get("ProgramW6432"), r"C:\Program Files"}:
        if not base:
            continue
        for exe in (Path(base) / "R").glob("R-*/bin/Rscript.exe"):
            version = tuple(int(n) for n in re.findall(r"\d+", exe.parents[1].name))
            candidates.append((version, exe))
    return str(max(candidates)[1]) if candidates else None


def locate_rscript() -> str | None:
    """Rscript, looked up now (not from the 30-second memory): for the environment probe, which runs once."""
    return _search_rscript()


def r_available() -> bool:
    return find_rscript() is not None


def _truncate(text: str) -> str:
    if len(text) <= OUTPUT_HEAD + OUTPUT_TAIL:
        return text
    return text[:OUTPUT_HEAD] + f"\n... ({len(text) - OUTPUT_HEAD - OUTPUT_TAIL} characters omitted in the middle) ...\n" + text[-OUTPUT_TAIL:]


class Kernel:
    def __init__(self, cwd: Path, session: str = "", language: str = "python") -> None:
        if language not in LANGUAGES:
            raise ValueError(f"unknown language {language}")
        self.language = language
        from biomni_ui.core import network_policy
        from biomni_ui.core.secrets_store import child_environment

        self.net_sig = network_policy.signature()  # a session started under another network policy is restarted (see Pool.get)
        env = {**child_environment(), **network_policy.env_for_session(), "PYTHONIOENCODING": "utf-8", "PYTHONUTF8": "1", "NO_PROXY": "localhost,127.0.0.1,::1", "MPLBACKEND": "Agg",
               "MATPLOTLIBRC": str(Path(__file__).resolve().parent / "mpl"), "BIOMNI_KERNEL_CWD": str(cwd),
               "BIOMNI_KERNEL_ROOT": str(Path(__file__).resolve().parent.parent.parent), "BIOMNI_KERNEL_SESSION": session}  # the session names the task whose permission questions this kernel raises
        if language == "r":
            r_lib = Path(__file__).resolve().parent.parent.parent / "ui_data" / "r_library"  # the packages installed for the app (ui_data/r_install.R), found wherever the app was started from
            if r_lib.is_dir():
                env["R_LIBS"] = str(r_lib) + (os.pathsep + env["R_LIBS"] if env.get("R_LIBS") else "")
            exe = find_rscript()
            if exe is None:
                raise RuntimeError("R is not installed on this computer (Rscript was not found), so the R session cannot start.")
            command = [exe, "--vanilla", str(R_SERVER)]
        else:
            exe = interpreters.selected_python()  # the Python the user chose for the notebook, else the Biomni environment's
            command = [exe, "-X", "utf8", str(SERVER)]
        self.exe = exe
        self.proc = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                     text=True, encoding="utf-8", errors="replace", cwd=str(cwd), env=env, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        self.lines: queue.Queue[dict] = queue.Queue()
        self.dead = False
        self.started = time.time()
        self.last_used = time.time()
        self.steps = 0
        self._next = 0
        self.ready_event = threading.Event()
        threading.Thread(target=self._read, daemon=True).start()

    def _read(self) -> None:
        try:
            for line in self.proc.stdout:  # type: ignore[union-attr]
                try:
                    msg = json.loads(line)
                    if msg.get("ready"):
                        self.ready_event.set()
                        continue
                    self.lines.put(msg)
                except ValueError:
                    continue
        except Exception:
            pass
        self.ready_event.set()
        self.lines.put({"closed": True})

    def alive(self) -> bool:
        return not self.dead and self.proc.poll() is None

    def kill(self) -> None:
        self.dead = True  # poll() can still say "running" for a moment after kill()
        try:
            self.proc.kill()
        except Exception:
            pass

    def _send(self, rid: int, payload: dict, code_file: str = "") -> bool:
        try:
            if self.language == "r":
                self.proc.stdin.write(f"{rid}\t{code_file or ':vars'}\n")  # type: ignore[union-attr]
            else:
                self.proc.stdin.write(json.dumps({"id": rid, **payload}, ensure_ascii=False) + "\n")  # type: ignore[union-attr]
            self.proc.stdin.flush()  # type: ignore[union-attr]
            return True
        except Exception:
            self.kill()
            return False

    def _exchange(self, payload: dict, timeout: float, cancel: Callable[[], bool], code_file: str = "") -> dict | str:
        """The session's reply to one request, or a text that says why there is none (cancelled, too slow, ended)."""
        self.last_used = time.time()
        self._next += 1
        rid = self._next
        name = LABEL[self.language]
        if not self._send(rid, payload, code_file):
            return f"The {name} session has ended. Run again (the earlier variables are gone)."
        t0 = time.time()
        while True:
            if cancel():
                self.kill()
                return "(cancelled)"
            if time.time() - t0 > timeout:
                self.kill()
                return (f"(this step took longer than {int(timeout)} seconds, so the {name} session was restarted and the earlier variables are gone. "
                        "Split the task into smaller steps, or use a faster approach.)")
            try:
                msg = self.lines.get(timeout=0.3)
            except queue.Empty:
                if self.proc.poll() is not None and self.lines.empty():  # the process is gone and said nothing more
                    return f"The {name} session exited unexpectedly (possibly out of memory or a code crash), and the earlier variables are gone. Run again."
                continue
            if msg.get("closed"):
                return f"The {name} session exited unexpectedly (possibly out of memory or a code crash), and the earlier variables are gone. Run again."
            if msg.get("ready"):
                continue
            if msg.get("id") == rid:
                self.last_used = time.time()
                return msg

    def run(self, code: str, timeout: int, cancel: Callable[[], bool]) -> str:
        path = ""
        if self.language == "r":  # the R session reads the code from a file, so no JSON has to be parsed in R
            fd, path = tempfile.mkstemp(suffix=".R", prefix="biomni_r_")
            with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
                fh.write(code)
            path = Path(path).as_posix()
        try:
            reply = self._exchange({"code": code}, timeout, cancel, path)
        finally:
            if path:
                try:
                    os.unlink(path)
                except OSError:
                    pass
        if isinstance(reply, str):
            return reply
        self.steps += 1
        text = (reply.get("out") or "").rstrip()
        err = (reply.get("err") or "").strip()
        if err:
            text = (text + "\n" if text else "") + err
        secs = float(reply.get("secs") or 0.0)
        out = _truncate(text) or "(no output)"
        if secs > 45.0:
            out += (
                f"\n\n[perf note: this python step took {secs:.1f}s. "
                "For independent API/database lookups or batch work, prefer `mpb.parallel({...})` or smaller batches.]"
            )
        return out

    def rebind(self, cwd: Path, session: str) -> bool:
        """Fast-claim a pre-warmed Python kernel for a specific conversation & cwd (< 5 ms)."""
        if self.language != "python" or not self.alive():
            return False
        reply = self._exchange({"chdir": str(cwd), "session": session}, 5.0, lambda: False)
        return isinstance(reply, dict) and not reply.get("err")

    def variables(self, timeout: float = 20) -> list[dict[str, str]]:
        """What the session holds now: [{"name", "type", "size"}], sorted by name. Empty when the session has nothing or does not answer."""
        reply = self._exchange({"vars": True}, timeout, lambda: False)
        if isinstance(reply, str):
            return []
        if self.language == "r":
            rows = [line.split("\t") for line in (reply.get("out") or "").splitlines() if line.strip()]
            found = [{"name": r[0], "type": r[1] if len(r) > 1 else "", "size": r[2] if len(r) > 2 else ""} for r in rows]
        else:
            found = [{"name": str(v.get("name", "")), "type": str(v.get("type", "")), "size": str(v.get("size", ""))} for v in reply.get("vars") or []]
        return sorted(found, key=lambda v: v["name"])


class Pool:
    """One kernel per conversation and language (None = a throw-away one that the caller closes), a few at a time, idle ones are retired."""

    def __init__(self) -> None:
        self._kernels: dict[str, Kernel] = {}
        self._warm: Kernel | None = None
        self._warming = False
        self._lock = threading.Lock()
        atexit.register(self.close_all)

    def _spawn_warm_bg(self) -> None:
        if os.environ.get("BIOMNI_NO_WARM_KERNEL"):
            return
        with self._lock:
            if self._warming or (self._warm is not None and self._warm.alive()):
                return
            self._warming = True

        def _worker() -> None:
            k: Kernel | None = None
            try:
                base_cwd = Path(__file__).resolve().parent.parent.parent
                k = Kernel(base_cwd, "__warm__")
                k.ready_event.wait(timeout=15.0)
                with self._lock:
                    if k.alive() and self._warm is None:
                        self._warm = k
                        k = None
            except Exception:
                pass
            finally:
                if k is not None:
                    k.kill()
                with self._lock:
                    self._warming = False

        threading.Thread(target=_worker, name="pykernel-warm", daemon=True).start()

    def ensure_warm_ready(self, timeout: float = 10.0) -> bool:
        self._spawn_warm_bg()
        deadline = time.time() + timeout
        while time.time() < deadline:
            with self._lock:
                if self._warm is not None and self._warm.alive() and self._warm.ready_event.is_set():
                    return True
            time.sleep(0.02)
        return False

    def _pop_warm_locked(self, net_sig: Any) -> Kernel | None:
        cand = self._warm
        if cand is None:
            return None
        if (
            not cand.alive()
            or not cand.ready_event.is_set()
            or cand.exe != interpreters.selected_python()
            or getattr(cand, "net_sig", None) not in (None, net_sig)
        ):
            self._warm = None
            cand.kill()
            return None
        self._warm = None
        return cand

    @staticmethod
    def _key(session: str, language: str) -> str:
        return session if language == "python" else f"{session}::{language}"

    def get(self, session: str, cwd: Path, language: str = "python") -> tuple[Kernel, bool]:
        """(kernel, True when it is a fresh one although the session had an earlier one that died)."""
        from biomni_ui.core import network_policy

        key = self._key(session, language)
        net_sig = network_policy.signature()
        cand: Kernel | None = None
        with self._lock:
            now = time.time()
            reset = False
            for stale in [k for k, v in self._kernels.items() if not v.alive() or now - v.last_used > IDLE_SECONDS]:
                dead = self._kernels.pop(stale)
                dead.kill()
                if stale == key:
                    reset = True
            k = self._kernels.get(key)
            if k is not None and language == "python" and k.exe != interpreters.selected_python():  # the user chose another Python: this step starts it fresh
                self._kernels.pop(key).kill()
                k = None
                reset = True
            if k is not None and getattr(k, "net_sig", None) not in (None, net_sig):  # the network policy changed: the session starts again under it
                self._kernels.pop(key).kill()
                k = None
                reset = True
            if k is not None:
                return k, reset
            while len(self._kernels) >= MAX_KERNELS:
                oldest = min(self._kernels, key=lambda x: self._kernels[x].last_used)
                self._kernels.pop(oldest).kill()
            if language == "python":
                cand = self._pop_warm_locked(net_sig)

        warm_hit = False
        new_k: Kernel | None = None
        if language == "python":
            if cand is not None:
                if cand.rebind(cwd, session):
                    new_k = cand
                    warm_hit = True
                else:
                    cand.kill()
            if new_k is None:
                new_k = Kernel(cwd, session)
            self._spawn_warm_bg()
        else:
            new_k = Kernel(cwd, session, language)

        try:
            from biomni_ui.core import perf_stats

            perf_stats.record_kernel(warm_hit=warm_hit)
        except Exception:
            pass

        with self._lock:
            existing = self._kernels.get(key)
            if existing is not None and existing.alive():
                new_k.kill()
                return existing, reset
            self._kernels[key] = new_k
            return new_k, reset

    def peek(self, session: str, language: str = "python") -> Kernel | None:
        with self._lock:
            k = self._kernels.get(self._key(session, language))
        return k if k is not None and k.alive() else None

    def close(self, session: str, language: str | None = None) -> None:
        """End the conversation's sessions: both languages, or only the one named."""
        keys = [self._key(session, lang) for lang in (LANGUAGES if language is None else (language,))]
        with self._lock:
            ended = [self._kernels.pop(key) for key in keys if key in self._kernels]
        for k in ended:
            k.kill()

    def close_all(self) -> None:
        with self._lock:
            ks, self._kernels = list(self._kernels.values()), {}
            warm, self._warm = self._warm, None
        for k in ks:
            k.kill()
        if warm is not None:
            warm.kill()


POOL = Pool()


def start_warm_pool() -> None:
    """Kick off background pre-warming of one standby Python kernel."""
    POOL._spawn_warm_bg()


def ensure_warm_ready(timeout: float = 10.0) -> bool:
    """Wait until a standby pre-warmed Python kernel is ready (used in tests/benchmarks)."""
    return POOL.ensure_warm_ready(timeout=timeout)


def run(session: str, code: str, cwd: Path, cancel: Callable[[], bool] = lambda: False, timeout: int = 180, language: str = "python") -> str:
    try:
        kernel, reset = POOL.get(session, cwd, language)
    except RuntimeError as e:  # R is not installed
        return str(e)
    text = kernel.run(code, timeout, cancel)
    if not kernel.alive():
        POOL.close(session, language)
    name = LABEL[language]
    return ((f"(the previous {name} session has ended; this is a new session, and the earlier variables are gone.)\n" if reset else "") + text)


def variables(session: str, language: str = "python") -> list[dict[str, str]]:
    """The variables of one running session ([] when there is none)."""
    kernel = POOL.peek(session, language)
    return kernel.variables() if kernel is not None else []
