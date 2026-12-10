import tempfile
import unittest
import uuid
from pathlib import Path
from unittest import mock

from biomni_ui.tools import pykernel

NEVER = lambda: False  # noqa: E731
HAS_R = pykernel.r_available()


class Base(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.dir = Path(self._tmp.name)
        self.session = "test-" + uuid.uuid4().hex[:8]
        self.addCleanup(pykernel.POOL.close, self.session)

    def tearDown(self):
        pykernel.POOL.close(self.session)
        self._tmp.cleanup()

    def py(self, code, **kw):
        return pykernel.run(self.session, code, self.dir, NEVER, language="python", **kw)

    def r(self, code, **kw):
        return pykernel.run(self.session, code, self.dir, NEVER, language="r", **kw)


class PythonVariables(Base):
    def test_variables_are_listed_without_modules_or_helpers(self):
        self.py("import math\nxs = [1, 2, 3]\nname = 'ada'")
        rows = {v["name"]: v for v in pykernel.variables(self.session)}
        self.assertEqual(rows["xs"], {"name": "xs", "type": "list", "size": "3"})
        self.assertEqual(rows["name"]["type"], "str")
        self.assertNotIn("math", rows)
        self.assertNotIn("find_tools", rows)

    def test_no_session_means_no_variables(self):
        self.assertEqual(pykernel.variables("never-started-" + self.session), [])


@unittest.skipUnless(HAS_R, "R is not installed on this machine")
class RSession(Base):
    def test_variables_survive_between_steps(self):
        self.r("x <- c(1, 2, 3)")
        self.assertEqual(self.r("sum(x)"), "[1] 6")

    def test_non_ascii_text_round_trips(self):
        self.assertEqual(self.r("cat('基因 TP53 ✓\\n')"), "基因 TP53 ✓")

    def test_messages_and_warnings_are_reported(self):
        out = self.r("message('note'); warning('careful'); 1")
        self.assertIn("[1] 1", out)
        self.assertIn("note", out)
        self.assertIn("Warning: careful", out)

    def test_an_error_keeps_the_output_before_it(self):
        out = self.r("print('before')\nstop('boom')\nprint('after')")
        self.assertIn('[1] "before"', out)
        self.assertIn("Error: boom", out)
        self.assertNotIn("after", out)
        self.assertEqual(self.r("1 + 1"), "[1] 2")  # the session is still there

    def test_quit_is_ignored(self):
        self.assertIn("ignored", self.r("quit()"))
        self.assertEqual(self.r("2 * 2"), "[1] 4")

    def test_variables_list_only_the_researchers_own(self):
        self.r("counts <- matrix(1:6, nrow = 2)\nlabel <- 'a'")
        rows = {v["name"]: v for v in pykernel.variables(self.session, "r")}
        self.assertEqual(rows["counts"]["size"], "2x3")
        self.assertEqual(rows["label"]["type"], "character")
        self.assertNotIn("run_code", rows)
        self.assertNotIn("json_str", rows)


@unittest.skipUnless(HAS_R, "R is not installed on this machine")
class Independence(Base):
    """P1-2 acceptance: Python and R each run code; a timeout or a cancel in one leaves the other alone."""

    def test_both_languages_run_in_one_conversation(self):
        self.py("shared = 41")
        self.r("shared <- 1")
        self.assertEqual(self.py("shared + 1"), "42")
        self.assertEqual(self.r("shared + 1"), "[1] 2")

    def test_an_r_timeout_does_not_touch_the_python_session(self):
        self.py("kept = 'python still here'")
        out = self.r("Sys.sleep(20)", timeout=2)
        self.assertIn("R session was restarted", out)
        self.assertEqual(self.py("kept"), "'python still here'")

    def test_a_python_timeout_does_not_touch_the_r_session(self):
        self.r("kept <- 'r still here'")
        out = self.py("import time\ntime.sleep(20)", timeout=2)
        self.assertIn("Python session was restarted", out)
        self.assertEqual(self.r("kept"), '[1] "r still here"')

    def test_a_timeout_says_the_variables_are_gone_and_they_really_are(self):
        self.r("v <- 1")
        timed_out = self.r("Sys.sleep(20)", timeout=2)
        self.assertIn("earlier variables are gone", timed_out)
        self.assertIn("FALSE", self.r("exists('v')"))

    def test_a_cancel_in_r_leaves_python_alone(self):
        self.py("keep = 7")
        out = pykernel.run(self.session, "Sys.sleep(20)", self.dir, lambda: True, language="r")
        self.assertEqual(out.splitlines()[-1], "(cancelled)")
        self.assertEqual(self.py("keep"), "7")

    def test_closing_the_conversation_ends_both(self):
        self.py("a = 1")
        self.r("b <- 1")
        self.assertIsNotNone(pykernel.POOL.peek(self.session, "python"))
        self.assertIsNotNone(pykernel.POOL.peek(self.session, "r"))
        pykernel.POOL.close(self.session)
        self.assertIsNone(pykernel.POOL.peek(self.session, "python"))
        self.assertIsNone(pykernel.POOL.peek(self.session, "r"))


class NoR(Base):
    def test_without_rscript_the_step_says_so_and_python_still_works(self):
        with mock.patch.object(pykernel, "find_rscript", return_value=None):
            out = self.r("1 + 1")
        self.assertIn("R is not installed", out)
        self.assertEqual(self.py("1 + 1"), "2")


if __name__ == "__main__":
    unittest.main()
