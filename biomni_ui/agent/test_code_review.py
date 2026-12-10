import tempfile
import unittest
from pathlib import Path
from unittest import mock

from biomni_ui.agent import code_review
from biomni_ui.core import permissions


class Review(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.dir = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def kinds(self, code: str) -> list[str]:
        return [f.kind for f in code_review.review(code, self.dir)]

    def test_plain_analysis_has_no_finding(self):
        code = "import pandas as pd\ndf = pd.DataFrame({'a': [1, 2]})\ndf.to_csv('out.csv')\nitems = [1, 2]\nitems.remove(1)\nprint(df.describe())"
        self.assertEqual(self.kinds(code), [])

    def test_deleting_a_file_is_found(self):
        self.assertEqual(self.kinds("import os\nos.remove('results.csv')"), ["delete"])
        self.assertEqual(self.kinds("import shutil\nshutil.rmtree('work')"), ["delete"])
        self.assertEqual(self.kinds("from pathlib import Path\nPath('a.txt').unlink()"), ["delete"])

    def test_writing_outside_the_folder_is_found(self):
        outside = str(self.dir.parent / "elsewhere.txt").replace("\\", "/")
        self.assertEqual(self.kinds(f"open({outside!r}, 'w').write('x')"), ["overwrite"])
        self.assertEqual(self.kinds("open('../up.txt', 'w').write('x')"), ["overwrite"])

    def test_writing_inside_the_folder_is_fine(self):
        self.assertEqual(self.kinds("open('notes.txt', 'w').write('x')"), [])
        self.assertEqual(self.kinds("open('data.csv').read()"), [])

    def test_a_save_call_with_an_outside_path_is_found(self):
        outside = str(self.dir.parent / "fig.png").replace("\\", "/")
        self.assertEqual(self.kinds(f"import matplotlib.pyplot as plt\nplt.savefig({outside!r})"), ["overwrite"])

    def test_a_shell_command_is_judged_by_the_shell_rules(self):
        self.assertEqual(self.kinds("import os\nos.system('git push origin main')"), ["command"])
        self.assertEqual(self.kinds("import subprocess\nsubprocess.run(['rm', '-rf', 'old'])"), ["command"])
        self.assertEqual(self.kinds("import os\nos.system('ls -la')"), [])

    def test_a_system_change_is_found(self):
        self.assertEqual(self.kinds("import os\nos.system('reg add HKLM\\\\Software\\\\X /v a')"), ["system"])

    def test_an_upload_with_a_file_is_found(self):
        self.assertEqual(self.kinds("import requests\nrequests.post('https://example.org/u', files={'f': open('a.csv', 'rb')})"), ["upload"])

    def test_a_plain_get_is_not_an_upload(self):
        self.assertEqual(self.kinds("import requests\nrequests.get('https://example.org')"), [])

    def test_code_that_does_not_parse_has_no_finding(self):
        self.assertEqual(self.kinds("def broken(:\n  pass"), [])


class ReviewR(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.dir = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def kinds(self, code: str) -> list[str]:
        return [f.kind for f in code_review.review(code, self.dir, "r")]

    def test_plain_r_analysis_has_no_finding(self):
        self.assertEqual(self.kinds("x <- c(1, 2)\nwrite.csv(data.frame(x), 'out.csv')\nggsave('fig.png')\nsystem.time(sum(x))"), [])

    def test_deleting_is_found(self):
        self.assertEqual(self.kinds("unlink('old.csv')"), ["delete"])
        self.assertEqual(self.kinds("file.remove('a', 'b')"), ["delete"])

    def test_writing_outside_the_folder_is_found(self):
        self.assertEqual(self.kinds("write.csv(df, '../up.csv')"), ["overwrite"])
        self.assertEqual(self.kinds("saveRDS(obj, '/tmp/obj.rds')"), ["overwrite"])

    def test_a_publishing_command_and_a_built_command_are_found(self):
        self.assertEqual(self.kinds("system('git push origin main')"), ["command"])
        self.assertEqual(self.kinds("system(paste('rm', f))"), ["command"])
        self.assertEqual(self.kinds("system('ls -la')"), [])

    def test_a_system_change_is_found(self):
        self.assertEqual(self.kinds("system('reg add HKLM\\\\Software\\\\X /v a')"), ["system"])


class NetworkInR(unittest.TestCase):
    CODE = "download.file('https://example.org/a.csv', 'a.csv')"

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)  # the decisions go to a temporary log, not to the real record
        patcher = mock.patch.object(code_review, "LOG", Path(self._tmp.name) / "log.jsonl")
        patcher.start()
        self.addCleanup(patcher.stop)
        self.addCleanup(self._tmp.cleanup)

    def test_r_that_reaches_the_network_is_refused_while_the_allowlist_is_on(self):
        for mode in ("allowlist", "strict"):
            with mock.patch("biomni_ui.core.network_policy.load", return_value={"mode": mode, "hosts": []}):
                text = code_review.gate(self.CODE, ".", None, "c", "full", language="r")
            self.assertIn("allowlist is on", text)
            self.assertIn(mode, text)

    def test_the_same_code_runs_when_the_allowlist_is_off(self):
        with mock.patch("biomni_ui.core.network_policy.load", return_value={"mode": "off", "hosts": []}):
            self.assertIsNone(code_review.gate(self.CODE, ".", None, "c", "full", language="r"))

    def test_r_without_network_use_runs_under_the_allowlist(self):
        with mock.patch("biomni_ui.core.network_policy.load", return_value={"mode": "strict", "hosts": []}):
            self.assertIsNone(code_review.gate("x <- read.csv('data.csv')\nsummary(x)", ".", None, "c", "full", language="r"))


class Gate(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.dir = Path(self._tmp.name)
        patcher = mock.patch.object(code_review, "LOG", self.dir / "log.jsonl")
        patcher.start()
        self.addCleanup(patcher.stop)

    def tearDown(self):
        self._tmp.cleanup()

    DELETE = "import os\nos.remove('results.csv')"

    def test_safe_code_runs_without_asking(self):
        asked = []
        self.assertIsNone(code_review.gate("print(1)", self.dir, lambda t, c: asked.append(t) or "allow", "c1", "auto"))
        self.assertEqual(asked, [])

    def test_a_deletion_asks_and_runs_only_on_a_yes(self):
        asked = []
        self.assertIsNone(code_review.gate(self.DELETE, self.dir, lambda t, c: asked.append(t) or "allow", "c1", "auto"))
        self.assertTrue(asked[0].startswith("Python: "))
        text = code_review.gate(self.DELETE, self.dir, lambda t, c: "deny", "c1", "auto")
        self.assertIn("did not allow", text)

    def test_with_nobody_to_ask_a_deletion_is_refused_even_in_the_full_tier(self):
        self.assertIn("Not run", code_review.gate(self.DELETE, self.dir, None, "c1", "full"))

    def test_the_full_tier_lets_a_publishing_command_through_without_asking(self):
        code = "import os\nos.system('git push origin main')"
        self.assertIsNone(code_review.gate(code, self.dir, None, "c1", "full"))
        self.assertIn("Not run", code_review.gate(code, self.dir, None, "c1", "auto"))

    def test_a_system_change_is_refused_even_when_the_researcher_would_say_yes(self):
        code = "import os\nos.system('reg add HKLM\\\\Software\\\\X /v a')"
        text = code_review.gate(code, self.dir, lambda t, c: "allow", "c1", "full")
        self.assertIn("changes the system", text)

    def test_the_decision_is_logged(self):
        code_review.gate(self.DELETE, self.dir, lambda t, c: "deny", "c1", "auto")
        self.assertIn("deny", (self.dir / "log.jsonl").read_text(encoding="utf-8"))


class Card(unittest.TestCase):
    def test_a_python_card_offers_once_or_deny_only(self):
        self.assertEqual(permissions.choices_for("Python: line 2: os.remove('a')"), ("once", "deny"))

    def test_an_answer_is_never_stored_for_a_python_step(self):
        # A "global" answer to a Python card counts as once and writes no grant.
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp, mock.patch.object(permissions, "GRANTS", Path(tmp) / "g.json"), \
                mock.patch.object(permissions, "_wait_answer", return_value="global"):
            verdict = permissions.decide("Python: x", "Python: x", "c1", "p1", True, lambda e: None, lambda: False, timeout=1)
            self.assertEqual(verdict, "allow")
            self.assertFalse(permissions.allowed("Python: x", "c1", "p1"))


class RecentLog(unittest.TestCase):
    def test_newest_first_and_bad_lines_skipped(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
            log = Path(d) / "log.jsonl"
            lines = ['{"ts": 1, "verdict": "allow", "findings": [{"kind": "delete", "line": 2, "detail": "x"}], "code": "a"}', "not json",
                     '{"ts": 2, "verdict": "refused", "findings": [], "code": "b"}']
            log.write_text("\n".join(lines) + "\n", encoding="utf-8")
            got = code_review.recent(10, log)
            self.assertEqual(got["total"], 2)
            self.assertEqual([e["verdict"] for e in got["entries"]], ["refused", "allow"])
            self.assertEqual(code_review.recent(1, log)["entries"][0]["code"], "b")

    def test_a_missing_file_is_empty(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
            self.assertEqual(code_review.recent(10, Path(d) / "none.jsonl"), {"entries": [], "total": 0})


if __name__ == "__main__":
    unittest.main()
