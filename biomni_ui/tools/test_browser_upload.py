"""A picture goes into an editor through its picture button, as in the official account editor: the file field is hidden inside the button. A real browser, with no window
(skipped where Microsoft Edge cannot be started), against the local rehearsal pages: nothing leaves this computer."""

from __future__ import annotations

import time
import unittest
from pathlib import Path
from unittest import mock

from biomni_ui.tools import browser_tool as bt
from biomni_ui.tools import rehearsal_sites as rs

FOLDER = Path(__file__).resolve().parents[2] / "ui_data" / "rehearsal"
OTHER = """<button id=b onclick="i.click()">上传附件</button><input type=file id=i style="display:none" onchange="window.got=this.files[0].name">
<button onclick="window.sent=1">发送图片</button><button onclick="window.pressed=1">下一步</button>
<div style="cursor:pointer" id=card><span>换封面</span><input type=file style="display:none" onchange="window.cover=this.files[0].name"></div>"""


class PictureButton(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try:
            from playwright.sync_api import sync_playwright

            cls.play = sync_playwright().start()
        except Exception as e:  # noqa: BLE001
            raise unittest.SkipTest(f"playwright cannot start here: {e}")
        try:
            cls.browser = cls.play.chromium.launch(channel="msedge", headless=True)
        except Exception as e:  # noqa: BLE001
            cls.play.stop()
            raise unittest.SkipTest(f"Microsoft Edge cannot be started here: {e}")
        cls.page = cls.browser.new_page()
        cls.httpd = rs.serve(0)
        cls.base = f"http://127.0.0.1:{cls.httpd.server_address[1]}"
        FOLDER.mkdir(parents=True, exist_ok=True)
        cls.picture = FOLDER / "upload_test.png"
        cls.picture.write_bytes(bytes.fromhex("89504e470d0a1a0a0000000d4948445200000001000000010806000000" "1f15c4890000000d49444154789c6360000000020001e221bc330000000049454e44ae426082"))

    @classmethod
    def tearDownClass(cls):
        cls.browser.close()
        cls.play.stop()
        cls.httpd.shutdown()
        cls.httpd.server_close()
        cls.picture.unlink(missing_ok=True)

    def setUp(self):
        for v in rs.STATE.values():
            v.clear()
        patch = mock.patch.object(bt, "_run", side_effect=lambda fn, timeout=120: fn(self.page))  # the tool's steps, on this page
        patch.start()
        self.addCleanup(patch.stop)

    def ref(self, start):
        found = [e for e in bt._elements(self.page) if str(e.get("name") or "").startswith(start)]
        self.assertTrue(found, f"“{start}” is not among the page's controls: {[e['name'] for e in bt._elements(self.page)]}")
        return found[0]

    def uploaded(self):
        for _ in range(50):
            if rs.STATE["uploads"]:
                return rs.STATE["uploads"]
            time.sleep(0.1)
        return []

    def test_the_picture_button_is_listed_and_takes_the_file(self):
        self.page.goto(self.base + "/mp/edit")
        button = self.ref("图片")
        self.assertIn("[picks a file", button["name"])
        self.page.click("#body")
        out = bt.upload(button["ref"], str(self.picture))
        self.assertIn("upload button", out)
        self.assertEqual([(u["kind"], u["name"]) for u in self.uploaded()], [("picture", "upload_test.png")])
        self.assertEqual(self.page.evaluate("document.querySelectorAll('#body img').length"), 1)
        self.assertEqual(rs.STATE["published"], [])

    def test_the_form_step_takes_the_button_by_its_name(self):
        self.page.goto(self.base + "/mp/edit")
        out = bt.fill_form(uploads=[{"label": "图片", "path": str(self.picture)}], read_after=False)
        self.assertNotIn("Nothing was done", out)
        self.assertEqual([u["kind"] for u in self.uploaded()], ["picture"])

    def test_other_upload_buttons_work_and_buttons_that_send_or_do_not_upload_are_not_pressed(self):
        self.page.set_content(OTHER)
        self.assertIn("upload button", bt.upload(self.ref("上传附件")["ref"], str(self.picture)))  # opens the file dialog from a script
        self.assertEqual(self.page.evaluate("window.got"), "upload_test.png")
        self.assertIn("upload button", bt.upload(self.ref("换封面")["ref"], str(self.picture)))  # a field hidden inside a clickable card
        self.assertEqual(self.page.evaluate("window.cover"), "upload_test.png")
        self.assertIn("Nothing was done", bt.upload(self.ref("发送图片")["ref"], str(self.picture)))
        self.assertIn("Nothing was done", bt.upload(self.ref("下一步")["ref"], str(self.picture)))
        self.assertEqual(self.page.evaluate("[window.sent || 0, window.pressed || 0]"), [0, 0])

    def test_a_paste_with_embedded_pictures_says_to_upload_them(self):
        self.page.goto(self.base + "/mp/edit")
        html = FOLDER / "paste_picture.html"
        html.write_text('<p>文字</p><p><img src="data:image/png;base64,AAAA" alt="x"></p>', encoding="utf-8")
        self.addCleanup(html.unlink)
        editor = next(e for e in bt._elements(self.page) if "[rich text editor]" in e["name"])
        self.assertIn("browser_upload", bt.paste_html(editor["ref"], str(html)))


if __name__ == "__main__":
    unittest.main()
