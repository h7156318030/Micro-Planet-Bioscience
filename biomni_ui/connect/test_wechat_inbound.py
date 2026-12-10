"""Pictures and files sent from WeChat to the proactive agent: each one is parsed from the message, downloaded and decrypted, kept in the uploads
folder (wechat), and given to the agent with the words that came with it. A file that cannot be fetched is said in the chat, and the rest still come."""

import base64
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from biomni_ui.connect import channels, wechat_ilink


def picture(hex_key="00112233445566778899aabbccddeeff", media=None):
    item = {"type": wechat_ilink.ITEM_IMAGE, "image_item": {"media": media or {"encrypt_query_param": "P1"}, "aeskey": hex_key}}
    return item


def file_item(name="paper.pdf", key="QUJD"):
    return {"type": wechat_ilink.ITEM_FILE, "file_item": {"media": {"encrypt_query_param": "F1", "aes_key": key}, "file_name": name, "len": "9"}}


class Parse(unittest.TestCase):
    def test_a_picture_gets_its_hex_key_as_the_media_key_form_it_reads(self):
        (entry,) = wechat_ilink.inbound_files({"item_list": [picture()]})
        self.assertEqual(entry["kind"], "picture")
        self.assertEqual(wechat_ilink.aes_key(entry["media"]["aes_key"]), bytes.fromhex("00112233445566778899aabbccddeeff"))

    def test_a_file_keeps_its_name_and_its_own_key(self):
        (entry,) = wechat_ilink.inbound_files({"item_list": [file_item("paper.pdf", "QUJD")]})
        self.assertEqual((entry["kind"], entry["name"], entry["media"]["aes_key"]), ("file", "paper.pdf", "QUJD"))

    def test_text_and_other_kinds_are_left_out(self):
        msg = {"item_list": [{"type": wechat_ilink.ITEM_TEXT, "text_item": {"text": "hi"}}, {"type": wechat_ilink.ITEM_VOICE, "voice_item": {}}]}
        self.assertEqual(wechat_ilink.inbound_files(msg), [])

    def test_an_item_with_no_address_is_left_out(self):
        self.assertEqual(wechat_ilink.inbound_files({"item_list": [{"type": wechat_ilink.ITEM_FILE, "file_item": {"media": {}}}]}), [])

    def test_the_download_is_the_voice_message_download_with_the_key(self):
        entry = wechat_ilink.inbound_files({"item_list": [file_item()]})[0]
        with mock.patch.object(wechat_ilink, "download_media", return_value=b"bytes") as dl:
            self.assertEqual(wechat_ilink.download_inbound(entry), b"bytes")
        dl.assert_called_once_with(entry["media"])


class Receive(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.tmp.cleanup)
        self.replies, self.errors, self.handled = [], [], []
        patches = [
            mock.patch.object(channels, "_wechat_folder", return_value=Path(self.tmp.name) / "wechat"),
            mock.patch.object(channels, "_reply", side_effect=lambda provider, chat, text: self.replies.append(text)),
            mock.patch.object(channels, "_record_error", side_effect=lambda provider, e: self.errors.append(str(e))),
            mock.patch.object(channels, "handle_inbound", side_effect=lambda provider, chat, name, text, now=None, files=(): self.handled.append((text, files)) or "收到。"),
        ]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)

    def test_a_file_is_saved_and_given_to_the_agent_by_its_place(self):
        with mock.patch.object(wechat_ilink, "download_inbound", return_value=b"%PDF-data"):
            channels._wechat_files("user-1", {"item_list": [file_item("paper.pdf")]})
        self.assertEqual((Path(self.tmp.name) / "wechat" / "paper.pdf").read_bytes(), b"%PDF-data")
        self.assertEqual(self.handled, [("（微信发来的文件）", ("wechat/paper.pdf",))])
        self.assertEqual(self.replies, ["收到。"])

    def test_the_words_that_came_with_a_picture_are_the_caption(self):
        msg = {"item_list": [{"type": wechat_ilink.ITEM_TEXT, "text_item": {"text": "这是什么"}}, picture()]}
        with mock.patch.object(wechat_ilink, "download_inbound", return_value=b"\x89PNG"):
            channels._wechat_files("user-1", msg)
        self.assertEqual(self.handled[0][0], "这是什么")
        self.assertEqual(self.handled[0][1], ("wechat/picture-2.jpg",))

    def test_a_file_that_cannot_be_fetched_is_said_and_recorded_and_nothing_is_handled(self):
        with mock.patch.object(wechat_ilink, "download_inbound", side_effect=wechat_ilink.WeChatError("WeChat's media server answered 400")):
            channels._wechat_files("user-1", {"item_list": [file_item("a.pdf")]})
        self.assertEqual(self.handled, [])
        self.assertEqual(len(self.errors), 1)
        self.assertIn("没有收到", self.replies[0])

    def test_one_failure_among_several_still_passes_the_rest(self):
        def fetch(entry):
            if entry["name"] == "bad.pdf":
                raise wechat_ilink.WeChatError("broken")
            return b"ok"

        msg = {"item_list": [file_item("bad.pdf"), file_item("good.pdf")]}
        with mock.patch.object(wechat_ilink, "download_inbound", side_effect=fetch):
            channels._wechat_files("user-1", msg)
        self.assertEqual(self.handled[0][1], ("wechat/good.pdf",))
        self.assertIn("有 1 个文件没有收到", self.replies[-1])


if __name__ == "__main__":
    unittest.main()
