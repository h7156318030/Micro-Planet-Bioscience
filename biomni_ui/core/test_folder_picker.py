"""The system folder dialog: what it returns, what it does when closed or broken, and that only the page on this computer may open it."""

import subprocess
import unittest
from types import SimpleNamespace
from unittest import mock

from fastapi.testclient import TestClient

from biomni_ui import server as srv
from biomni_ui.core import folder_picker


def done(out="", code=0, err=""):
    return SimpleNamespace(returncode=code, stdout=out, stderr=err)


class Pick(unittest.TestCase):
    def test_the_chosen_folder_is_returned_without_the_line_break(self):
        with mock.patch.object(folder_picker, "available", return_value=True), mock.patch.object(subprocess, "run", return_value=done("D:\\论文\\Papers\r\n")):
            self.assertEqual(folder_picker.pick(), "D:\\论文\\Papers")

    def test_a_closed_dialog_is_an_empty_answer_not_an_error(self):
        with mock.patch.object(folder_picker, "available", return_value=True), mock.patch.object(subprocess, "run", return_value=done("")):
            self.assertEqual(folder_picker.pick("D:\\"), "")

    def test_the_start_folder_and_title_reach_the_dialog_through_the_environment_not_the_script(self):
        with mock.patch.object(folder_picker, "available", return_value=True), mock.patch.object(subprocess, "run", return_value=done("")) as run:
            folder_picker.pick("D:\\it's mine", "Pick it")
        env = run.call_args.kwargs["env"]
        self.assertEqual((env["BIOMNI_PICK_START"], env["BIOMNI_PICK_TITLE"]), ("D:\\it's mine", "Pick it"))
        self.assertNotIn("it's mine", run.call_args.args[0][-1])

    def test_a_failure_and_a_system_without_the_dialog_say_so(self):
        with mock.patch.object(folder_picker, "available", return_value=True), mock.patch.object(subprocess, "run", return_value=done("", 1, "boom")):
            with self.assertRaises(RuntimeError):
                folder_picker.pick()
        with mock.patch.object(folder_picker, "available", return_value=False):
            with self.assertRaises(RuntimeError):
                folder_picker.pick()


class Api(unittest.TestCase):
    def test_a_page_from_another_device_cannot_open_the_dialog_on_this_desktop(self):
        remote = TestClient(srv.app, client=("192.168.1.20", 5000))
        self.assertIn(remote.post("/api/system/pick-folder", json={}).status_code, (401, 403))  # refused by the access token, or by the route itself

    def test_the_page_on_this_computer_gets_the_path(self):
        local = TestClient(srv.app, client=("127.0.0.1", 5000))
        with mock.patch.object(folder_picker, "pick", return_value="E:\\Library"):
            self.assertEqual(local.post("/api/system/pick-folder", json={"start": "E:\\"}).json(), {"path": "E:\\Library"})
        with mock.patch.object(folder_picker, "pick", side_effect=RuntimeError("no dialog")):
            self.assertEqual(local.post("/api/system/pick-folder", json={}).status_code, 501)


if __name__ == "__main__":
    unittest.main()
