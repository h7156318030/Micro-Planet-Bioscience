import tempfile
import unittest
from pathlib import Path

from biomni_ui.core import doctor


def _all_ok(**over):
    args = dict(
        setup_problem=None,
        agent_error=None,
        agent_ready=True,
        data_dir=Path(tempfile.mkdtemp()),
        dpapi_ok=True,
        python_probe=lambda names=(): ([n for n in names], []),
        r_probe=lambda: {"available": True, "have": ["DESeq2"], "missing": []},
    )
    args.update(over)
    return args


class Checks(unittest.TestCase):
    def test_no_model_is_a_failure_with_a_fix(self):
        row = doctor.check_model("No model is set up yet.")
        self.assertEqual(row["status"], "fail")
        self.assertIn("Settings", row["fix"])

    def test_a_ready_model_is_ok(self):
        self.assertEqual(doctor.check_model(None)["status"], "ok")

    def test_an_agent_error_is_a_failure_and_shows_the_error(self):
        row = doctor.check_agent("RuntimeError: boom", False)
        self.assertEqual(row["status"], "fail")
        self.assertIn("boom", row["detail"])

    def test_a_starting_agent_is_only_a_warning(self):
        self.assertEqual(doctor.check_agent(None, False)["status"], "warn")

    def test_an_unwritable_data_folder_is_a_failure(self):
        # A path under a regular file cannot be created, on any platform.
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            blocker = Path(tmp) / "file.txt"
            blocker.write_text("x", encoding="utf-8")
            row = doctor.check_storage(blocker / "ui_data")
        self.assertEqual(row["status"], "fail")
        self.assertIn("Cannot write", row["detail"])

    def test_a_writable_data_folder_is_ok_and_leaves_no_probe_file(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            row = doctor.check_storage(Path(tmp))
            leftovers = list(Path(tmp).iterdir())
        self.assertEqual(row["status"], "ok")
        self.assertEqual(leftovers, [])

    def test_no_dpapi_is_a_warning_about_plain_text_keys(self):
        row = doctor.check_secrets(False)
        self.assertEqual(row["status"], "warn")
        self.assertIn("plain text", row["detail"])

    def test_missing_python_packages_are_listed_as_a_warning(self):
        row = doctor.check_python_packages(["numpy"], ["scanpy", "squidpy"])
        self.assertEqual(row["status"], "warn")
        self.assertIn("scanpy, squidpy", row["detail"])

    def test_all_python_packages_present_is_ok(self):
        self.assertEqual(doctor.check_python_packages(["numpy"], [])["status"], "ok")

    def test_r_not_probed_yet_is_a_warning_not_a_failure(self):
        self.assertEqual(doctor.check_r(None)["status"], "warn")

    def test_no_rscript_is_a_warning_because_python_tools_still_work(self):
        row = doctor.check_r({"available": False, "have": [], "missing": ["Seurat"]})
        self.assertEqual(row["status"], "warn")
        self.assertIn("Python analyses are not affected", row["fix"])


class Run(unittest.TestCase):
    def test_everything_ok_gives_ok_overall(self):
        report = doctor.run(**_all_ok())
        self.assertEqual(report["status"], "ok")
        self.assertEqual({c["id"] for c in report["checks"]},
                         {"model", "agent", "storage", "secrets", "runtime", "python-sc", "python-stats", "python-omics", "python-chem", "pdf", "r"})

    def test_one_failure_makes_the_overall_status_fail(self):
        report = doctor.run(**_all_ok(setup_problem="No model is set up yet."))
        self.assertEqual(report["status"], "fail")

    def test_warnings_alone_make_the_overall_status_warn(self):
        report = doctor.run(**_all_ok(dpapi_ok=False))
        self.assertEqual(report["status"], "warn")

    def test_probes_are_called_once_each(self):
        calls = {"py": 0, "r": 0}

        def py(names=()):
            calls["py"] += 1
            return ([], [])

        def r():
            calls["r"] += 1
            return None

        doctor.run(**_all_ok(python_probe=py, r_probe=r))
        self.assertEqual(calls, {"py": 5, "r": 1})  # four fields and the PDF group


if __name__ == "__main__":
    unittest.main()
