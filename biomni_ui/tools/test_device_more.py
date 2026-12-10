"""The steps added to the computer tools: moving the mouse, a zoomed picture, a window's state, and waiting for a control."""

import tempfile
import unittest
from pathlib import Path
from unittest import mock

from biomni_ui.tools import computer_tool as ct
from biomni_ui.tools import device_agent as dev
from biomni_ui.tools import uia_tool as ut


class Gui:
    def __init__(self):
        self.moved = []

    def size(self):
        return (1920, 1080)

    def moveTo(self, x, y, duration=0):
        self.moved.append((x, y))

    def screenshot(self, region=None):
        from PIL import Image

        w, h = (region[2], region[3]) if region else (1920, 1080)
        return Image.new("RGB", (w, h), "white")


class Computer(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self._shots = ct.SHOTS
        ct.SHOTS = Path(self._tmp.name)
        self.gui = Gui()
        self._g = mock.patch.object(ct, "_gui", return_value=self.gui)
        self._g.start()

    def tearDown(self):
        self._g.stop()
        ct.SHOTS = self._shots
        self._tmp.cleanup()

    def test_the_mouse_moves_inside_the_screen_and_not_outside(self):
        self.assertIn("Moved the mouse", ct.move(100, 200))
        self.assertEqual(self.gui.moved, [(100, 200)])
        self.assertIn("off the screen", ct.move(5000, 10))

    def test_a_zoomed_picture_is_enlarged_and_its_corners_may_come_in_any_order(self):
        out = ct.zoom(400, 300, 100, 100, 3)
        self.assertIn("900x600 pixels, 3x", out)
        self.assertTrue(list(Path(self._tmp.name).glob("zoom-*.png")))
        self.assertIn("too small", ct.zoom(10, 10, 12, 12))
        self.assertIn("4x", ct.zoom(0, 0, 100, 100, 9))  # the scale is capped

    def test_a_window_state_needs_a_known_state_and_a_window(self):
        self.assertIn("maximize, minimize or restore", ct.window_state("Word", "explode"))
        self.assertIn("No window", ct.window_state("no such window title xyz", "maximize"))


class Waiting(unittest.TestCase):
    def test_the_wait_returns_when_the_control_appears_and_gives_up_when_it_does_not(self):
        answers = [{"error": "No control matches name 'OK'."}, {"control": {"name": "OK", "type": "Button"}}]
        with mock.patch.object(ut, "_run", side_effect=lambda a: answers.pop(0)), mock.patch.object(ut, "_line", return_value="[1] Button “OK”"), mock.patch("time.sleep"):
            self.assertIn("is there", ut.wait("Dialog", "OK", 5))
        with mock.patch.object(ut, "_run", return_value={"error": "No control matches name 'Z'."}), mock.patch("time.sleep"), mock.patch("time.time", side_effect=[0, 0, 100]):
            self.assertIn("did not appear", ut.wait("Dialog", "Z", 1))


class Offered(unittest.TestCase):
    def test_the_new_steps_are_offered_with_the_computer_switch_and_reach_the_tools(self):
        for name in ("computer_move", "computer_zoom", "computer_window", "ui_wait"):
            self.assertIn(name, dev.COMPUTER_NAMES)
        with mock.patch.object(ct, "move", return_value="m") as m:
            self.assertEqual(dev.call("computer_move", {"x": 3, "y": 4}), "m")
            m.assert_called_once_with(3, 4)
        with mock.patch.object(ut, "wait", return_value="w") as w:
            self.assertEqual(dev.call("ui_wait", {"window": "A", "name": "B", "seconds": 5}), "w")
            w.assert_called_once()


class Guidance(unittest.TestCase):
    def test_the_agent_is_told_how_to_use_the_new_steps(self):
        from biomni_ui.agent import native_agent as na

        for word in ("browser_wait_for", "browser_console", "browser_tabs", "browser_hover", "browser_check", "mode tree", "browser_resume"):
            self.assertIn(word, na.BROWSER_HINT)
        for word in ("computer_zoom", "computer_move", "computer_window", "ui_wait"):
            self.assertIn(word, na.COMPUTER_HINT)


if __name__ == "__main__":
    unittest.main()
