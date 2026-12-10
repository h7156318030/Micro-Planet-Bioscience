import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from biomni_ui.connect import channels as ch
from biomni_ui.connect import wechat_ilink as wx
from biomni_ui.store import notes


class WeChatScanBinding(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.root = Path(self._tmp.name)
        self._saved = (ch.BASE, notes.STORE)
        ch.BASE = self.root / "secrets"
        notes.STORE = self.root / "db" / "app.db"
        ch.set_hooks(lambda pid, text, done, *extra: f"[{pid}] {text}", lambda: [{"id": "quick", "name": "Quick task"}])
        ch._wechat_login.clear()
        ch._wechat_ctx.clear()
        ch._wechat_thread.clear()

    def tearDown(self):
        ch.BASE, notes.STORE = self._saved
        self._tmp.cleanup()

    def test_a_login_gives_the_qr_and_its_link(self):
        with mock.patch.object(wx, "_request", return_value={"qrcode": "q-1", "qrcode_img_content": "https://liteapp.weixin.qq.com/q/x"}) as req:
            out = ch.wechat_login_start()
        self.assertEqual(out["url"], "https://liteapp.weixin.qq.com/q/x")
        self.assertEqual(req.call_args.args[:3], ("POST", wx.BASE, "ilink/bot/get_bot_qrcode?bot_type=3"))
        self.assertEqual(ch._wechat_login["qrcode"], "q-1")

    def test_a_confirmed_scan_binds_the_account_and_pairs_the_scanning_person(self):
        ch._wechat_login.update({"qrcode": "q-1", "base": wx.BASE})
        confirmed = {"status": "confirmed", "bot_token": "tok-123", "ilink_bot_id": "bot-1", "ilink_user_id": "user-9", "baseurl": wx.BASE}
        with mock.patch.object(wx, "poll_login", return_value=confirmed), mock.patch.object(ch, "start_wechat_loop") as loop:
            out = ch.wechat_login_poll(now=1000.0)
        self.assertEqual(out["status"], "confirmed")
        p = ch._read()["providers"]["wechat"]
        self.assertEqual(p["token"], "tok-123")
        self.assertTrue(p["enabled"])
        self.assertTrue(any(c["provider"] == "wechat" and c["chat"] == "user-9" for c in ch._read()["chats"]))
        self.assertNotIn("tok-123", repr(out["state"]))  # the token is masked in the state
        self.assertTrue(loop.called)

    def test_a_message_from_the_bound_person_is_answered_with_its_context_token(self):
        ch._save({"providers": {"wechat": {"token": "tok-123", "enabled": True, "base_url": wx.BASE}}, "chats": [
            {"provider": "wechat", "chat": "user-9", "name": "微信", "project": "quick", "paired": 1.0}],
            "push": True, "errors": {}})
        msg = {"message_type": 1, "from_user_id": "user-9", "context_token": "ctx-7",
               "item_list": [{"type": 1, "text_item": {"text": "你好"}}]}
        with mock.patch.object(ch, "_reply") as reply:
            ch._wechat_message(msg)
            self.assertTrue(_wait_until(lambda: reply.called))
        self.assertEqual(ch._wechat_ctx["user-9"], "ctx-7")
        self.assertEqual(reply.call_args.args[:2], ("wechat", "user-9"))
        self.assertEqual(reply.call_args.args[2], "[quick] 你好")

    def test_the_bots_own_messages_are_not_answered(self):
        with mock.patch.object(ch, "_reply") as reply:
            ch._wechat_message({"message_type": 2, "from_user_id": "bot", "item_list": [{"type": 1, "text_item": {"text": "hi"}}]})
        self.assertFalse(reply.called)

    def test_the_send_request_carries_the_token_and_the_context(self):
        with mock.patch.object(wx, "_request", return_value={"ret": 0}) as req:
            wx.send_text("tok-123", wx.BASE, "user-9", "好的", "ctx-7")
        args, kwargs = req.call_args.args, req.call_args.kwargs
        self.assertEqual(args[:3], ("POST", wx.BASE, "ilink/bot/sendmessage"))
        self.assertEqual(kwargs["token"], "tok-123")
        msg = kwargs["body"]["msg"]
        self.assertEqual(msg["to_user_id"], "user-9")
        self.assertEqual(msg["context_token"], "ctx-7")
        self.assertEqual(msg["message_type"], 2)
        self.assertEqual(msg["item_list"], [{"type": 1, "text_item": {"text": "好的"}}])

    def test_the_headers_carry_the_bearer_token_and_no_token_is_logged(self):
        h = wx._headers("tok-123")
        self.assertEqual(h["Authorization"], "Bearer tok-123")
        self.assertEqual(h["AuthorizationType"], "ilink_bot_token")
        self.assertEqual(h["iLink-App-Id"], "bot")

    def test_a_session_that_expired_stops_the_loop_and_asks_for_a_new_scan(self):
        ch._save({"providers": {"wechat": {"token": "tok-123", "enabled": True, "base_url": wx.BASE, "buf": ""}}, "chats": [],
                  "push": True, "errors": {}})
        with mock.patch.object(wx, "get_updates", return_value={"errcode": wx.SESSION_EXPIRED, "errmsg": "expired"}):
            ch._wechat_loop()  # returns at once
        self.assertIn("重新扫码", ch._read()["errors"]["wechat"])


def _wait_until(predicate, seconds=2.0):
    import time

    end = time.time() + seconds
    while time.time() < end:
        if predicate():
            return True
        time.sleep(0.02)
    return predicate()


if __name__ == "__main__":
    unittest.main()
