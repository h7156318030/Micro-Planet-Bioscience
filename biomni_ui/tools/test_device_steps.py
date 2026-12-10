"""The browser and computer steps the agent gets: the credential guard, the permission gate of each step, the upload limited to the app's
folders, and the program and window steps. The browser and the screen are stand-ins; the program and window lookups are real."""

from __future__ import annotations

import unittest
from unittest import mock

from biomni_ui.tools import browser_tool as bt
from biomni_ui.tools import computer_tool as ct
from biomni_ui.tools import device_agent as da


class CredentialGuard(unittest.TestCase):
    def test_passwords_codes_and_card_or_identity_numbers_are_never_filled_by_the_agent(self):
        for label in ("Password", "Enter your password", "验证码", "身份证号码", "Card number", "CVV", "银行卡号"):
            self.assertTrue(bt.credential_field(label), label)
        for label in ("Full name", "姓名", "Email", "Cover letter", "期望薪资"):
            self.assertFalse(bt.credential_field(label), label)


class Gate(unittest.TestCase):
    def test_each_new_browser_step_asks_the_site_permission_and_is_refused_without_it(self):
        permit = mock.Mock(return_value="deny")
        with mock.patch.object(bt, "current_host", return_value="jobs.example.org"), mock.patch.object(bt, "audit"):
            for name, args in (("browser_fill", {"fields": []}), ("browser_upload", {"ref": 3, "path": "cv.pdf"}),
                               ("browser_find", {"text": "x"}), ("browser_choose", {"ref": 1, "option": "y"})):
                out = da.gate(name, args, permit, "c1")
                if name in ("browser_fill", "browser_upload"):
                    self.assertIsNotNone(out, name)
                else:
                    self.assertIsNotNone(out, name)  # any browser step needs permission; the deny refuses it

    def test_a_computer_program_start_is_asked_each_time(self):
        permit = mock.Mock(return_value="allow")
        with mock.patch.object(ct, "audit"):
            self.assertIsNone(da.gate("computer_open_program", {"name": "word"}, permit, "c1"))
        self.assertTrue(permit.call_args.args[0].startswith("Computer: open "))  # asked for this step, not remembered

    def test_the_new_steps_are_offered_with_the_switches(self):
        names = da.offered(lambda k: True)
        for n in ("browser_fill", "browser_upload", "browser_choose", "browser_find", "computer_open_program", "computer_windows",
                  "computer_focus", "computer_paste"):
            self.assertIn(n, names)


class Upload(unittest.TestCase):
    def test_a_file_outside_the_app_folders_is_refused_before_the_page_is_touched(self):
        with mock.patch.object(bt, "_run") as run:
            with self.assertRaises(ValueError):
                bt.upload(3, "C:/Windows/win.ini")
        run.assert_not_called()


class Programs(unittest.TestCase):
    def test_word_is_found_on_this_computer(self):
        path = ct.program_path("word")
        if path is None:
            self.skipTest("Microsoft Word is not installed on this computer")
        self.assertTrue(path.lower().endswith("winword.exe"))

    def test_an_unknown_program_is_said_not_found_and_nothing_is_started(self):
        with mock.patch.object(ct, "program_path", return_value=None), mock.patch("subprocess.Popen") as popen:
            out = ct.open_program("no-such-program-xyz")
        popen.assert_not_called()
        self.assertIn("No program", out)

    def test_the_open_windows_are_listed_by_title(self):
        titles = ct.windows()
        self.assertIsInstance(titles, list)
        self.assertTrue(all(isinstance(t, str) and t for t in titles))

    def test_focus_says_when_no_window_has_the_title(self):
        self.assertIn("No window", ct.focus("zzz-no-such-window-title-xyz"))


if __name__ == "__main__":
    unittest.main()
