"""The optional packages list: what is offered, that a preview installs nothing, that an install needs the confirmation, and that a mounted folder reaches the agent's PATH."""

import tempfile
import unittest
from pathlib import Path
from unittest import mock

from biomni_ui.store import optional_packages as op


class Listing(unittest.TestCase):
    def test_every_python_entry_has_a_pip_name_and_a_reason_and_none_is_also_unavailable(self):
        ids = [e["id"] for e in op.PYTHON]
        self.assertEqual(len(ids), len(set(ids)))
        for e in op.PYTHON:
            self.assertTrue(e["pip"] and e["why"] and e["title"])
        self.assertFalse({e["id"] for e in op.UNAVAILABLE} & set(ids))  # a package is offered or explained, not both
        for e in op.UNAVAILABLE:
            self.assertTrue(e["reason"] and e["way"])

    def test_the_listing_says_what_is_installed_and_what_programs_are_found(self):
        with mock.patch.object(op, "installed_version", side_effect=lambda n: "1.2" if n == "pyranges" else ""), mock.patch.object(op, "_which", return_value=""):
            got = op.listing()
        by = {e["id"]: e for e in got["python"]}
        self.assertTrue(by["pyranges"]["installed"] and by["pyranges"]["version"] == "1.2")
        self.assertFalse(by["lazyslide"]["installed"])
        self.assertTrue(all(c["found"] == "" for c in got["cli"]))
        self.assertTrue(any(c["windows"] == "no" for c in got["cli"]))  # programs with no Windows build say so


class Install(unittest.TestCase):
    def setUp(self):
        op._jobs.clear()

    def test_a_preview_installs_nothing_and_lists_what_would_be_added(self):
        calls = []

        def pip(args, timeout):
            calls.append(args)
            return 0, "Collecting x\nWould install pyranges-0.1.7 ncls-0.0.68 sorted-nearest-0.0.39\n"

        got = op.preview(["pyranges"], pip)
        self.assertIn("--dry-run", calls[0])
        self.assertEqual(got["would_install"], ["pyranges-0.1.7", "ncls-0.0.68", "sorted-nearest-0.0.39"])

    def test_nothing_is_installed_without_the_confirmation_and_unknown_ids_are_refused(self):
        pip = mock.Mock(return_value=(0, ""))
        with self.assertRaises(ValueError):
            op.install(["pyranges"], confirmed=False, pip=pip)
        with self.assertRaises(ValueError):
            op.install(["pysam"], confirmed=True, pip=pip)  # no Windows wheel: not offered
        with self.assertRaises(ValueError):
            op.install([], confirmed=True, pip=pip)
        pip.assert_not_called()

    def test_a_confirmed_install_runs_pip_with_exactly_the_chosen_packages(self):
        seen = []

        def pip(args, timeout):
            seen.append(args)
            return 0, "Successfully installed pyranges-0.1.7"

        op.install(["pyranges", "openbabel"], confirmed=True, pip=pip, wait=True)
        self.assertEqual(seen[0][0], "install")
        self.assertEqual(seen[0][-2:], ["pyranges", "openbabel-wheel"])
        st = op.listing()["jobs"]["python"]
        self.assertEqual(st["state"], "done")
        self.assertIn("Successfully installed pyranges-0.1.7", st["log"])

    def test_a_failed_install_says_so(self):
        op.install(["pyranges"], confirmed=True, pip=lambda a, t: (1, "ERROR: no matching distribution"), wait=True)
        st = op.listing()["jobs"]["python"]
        self.assertEqual(st["state"], "failed")
        self.assertTrue(any("pip failed" in line for line in st["log"]))


class MountedFolders(unittest.TestCase):
    def test_a_mounted_folder_with_programs_is_on_the_agents_path_and_a_program_in_it_is_found(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp, mock.patch.object(op, "STORE", Path(tmp) / "store" / "optional_tools.json"), mock.patch.object(op, "BIN", Path(tmp) / "none"):
            tools = Path(tmp) / "bio-tools"
            tools.mkdir()
            with self.assertRaises(ValueError):
                op.mount_folder(str(tools))  # empty
            with self.assertRaises(ValueError):
                op.mount_folder("relative/path")
            (tools / "plink2.exe").write_bytes(b"MZ")
            self.assertEqual(op.mount_folder(str(tools)), [str(tools)])
            self.assertEqual(op.tool_folders(), [str(tools)])
            self.assertTrue(op._which("plink2").lower().endswith("plink2.exe"))
            from biomni_ui.agent import native_agent as na

            self.assertIn(str(tools), na.shell_environment()["PATH"].split(";"))
            self.assertEqual(op.mount_folder(str(tools), add=False), [])  # unmounting is not deleting
            self.assertTrue((tools / "plink2.exe").exists())


class ExtensionPacks(unittest.TestCase):
    def setUp(self):
        op._jobs.clear()

    def test_packs_report_missing_partial_and_installed_states(self):
        with mock.patch.object(op, "installed_version", side_effect=lambda n: "1.0" if n in ("matplotlib", "scipy") else ""):
            got = op.listing()
        by = {p["id"]: p for p in got["packs"]}
        self.assertTrue(by["analysis"]["partial"])
        self.assertFalse(by["analysis"]["installed"])
        self.assertEqual(by["analysis"]["installed_packages"], ["matplotlib", "scipy"])
        self.assertIn("lifelines", by["analysis"]["missing_packages"])
        self.assertFalse(by["genomics"]["partial"])
        self.assertFalse(by["genomics"]["installed"])
        self.assertTrue(any(m["id"] == "tuna" for m in got["mirrors"]))

    def test_pack_install_requires_confirmation_and_uses_mirror_and_target(self):
        seen = []

        def fake_pip(args, timeout):
            seen.append(args)
            return 0, "Successfully installed matplotlib"

        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp, mock.patch.object(op, "PACKAGES_DIR", Path(tmp) / "packages"), mock.patch.object(op, "installed_version", return_value=""):
            with self.assertRaises(ValueError):
                op.install_pack("analysis", confirmed=False, pip=fake_pip)
            with self.assertRaises(ValueError):
                op.install_pack("does-not-exist", confirmed=True, pip=fake_pip)
            st = op.install_pack("analysis", confirmed=True, mirror="tuna", pip=fake_pip, wait=True)
        self.assertEqual(st["state"], "done")
        self.assertIn("--target", seen[0])
        self.assertIn("https://pypi.tuna.tsinghua.edu.cn/simple", seen[0])
        self.assertIn("matplotlib", seen[0])


if __name__ == "__main__":
    unittest.main()
