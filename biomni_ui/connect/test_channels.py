import json
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from biomni_ui.connect import channels as ch
from biomni_ui.store import notes, plans

TOKEN = "123456:" + "A" * 35
HOOK = "https://open.feishu.cn/open-apis/bot/v2/hook/abcdefgh1234"
WECOM = "https://qyapi.weixin.qq.com/cgi-bin/webhook/send?key=abcdefgh1234"


def wait_for(predicate, seconds=2.0):
    end = time.time() + seconds
    while time.time() < end:
        if predicate():
            return True
        time.sleep(0.02)
    return predicate()


class Channels(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.root = Path(self._tmp.name)
        self._saved = (ch.BASE, notes.STORE)
        ch.BASE = self.root / "secrets"
        notes.STORE = self.root / "db" / "app.db"
        self.projects = [{"id": "quick", "name": "Quick task"}, {"id": "p1", "name": "Beta study"}]
        ch.set_hooks(lambda pid, text, done, *extra: f"[{pid}] {text}", lambda: self.projects)

    def tearDown(self):
        ch.BASE, notes.STORE = self._saved
        self._tmp.cleanup()

    def pair(self, chat="42", provider="telegram"):
        code = ch.new_pair_code()["pair_code"]
        return code, ch.handle_inbound(provider, chat, "Ana", code)

    def test_tokens_and_addresses_are_checked_and_saved_ones_are_masked(self):
        with self.assertRaisesRegex(ValueError, "BotFather"):
            ch.save_provider("telegram", token="not a token")
        with self.assertRaisesRegex(ValueError, "group bot address"):
            ch.save_provider("feishu", webhook="https://evil.example.com/hook")
        with self.assertRaisesRegex(ValueError, "Paste"):
            ch.save_provider("wecom", enabled=True)
        ch.save_provider("telegram", token=TOKEN)
        s = ch.state()
        tg = next(p for p in s["providers"] if p["id"] == "telegram")
        self.assertTrue(tg["configured"])
        self.assertEqual(tg["hint"], "••••" + TOKEN[-4:])
        self.assertNotIn(TOKEN, repr(s))

    def test_a_chat_is_paired_once_with_a_live_code(self):
        now = 1000.0
        code = ch.new_pair_code(now)["pair_code"]
        self.assertEqual(len(code), 6)
        self.assertEqual(ch.handle_inbound("telegram", "42", "Ana", "hello", now), ch.UNPAIRED_REPLY)
        wrong = "111111" if code != "111111" else "222222"
        self.assertEqual(ch.handle_inbound("telegram", "42", "Ana", wrong, now), ch.UNPAIRED_REPLY)
        self.assertEqual(ch.handle_inbound("telegram", "42", "Ana", f"/pair {code}", now), ch.PAIRED_REPLY)
        self.assertEqual(ch.state(now)["pair_code"], "")
        self.assertEqual(ch.handle_inbound("telegram", "43", "Bo", code, now), ch.UNPAIRED_REPLY)

    def test_an_expired_code_does_not_pair(self):
        code = ch.new_pair_code(1000.0)["pair_code"]
        later = 1000.0 + ch.PAIR_TTL + 1
        self.assertEqual(ch.state(later)["pair_code"], "")
        self.assertEqual(ch.handle_inbound("telegram", "42", "Ana", code, later), ch.UNPAIRED_REPLY)

    def test_a_paired_chat_talks_to_the_agent_and_switches_projects(self):
        self.pair("42")
        self.assertEqual(ch.handle_inbound("telegram", "42", "Ana", "what now?"), "[quick] what now?")
        self.assertIn("1. Quick task", ch.handle_inbound("telegram", "42", "Ana", "/projects"))
        self.assertIn("Beta study", ch.handle_inbound("telegram", "42", "Ana", "/project beta"))
        self.assertEqual(ch.handle_inbound("telegram", "42", "Ana", "hello"), "[p1] hello")
        self.assertIn("没有找到", ch.handle_inbound("telegram", "42", "Ana", "/project nothing"))
        self.assertEqual(ch.state()["chats"][0]["project"], "Beta study")

    def test_an_error_from_the_agent_is_sent_back_as_its_reason(self):
        self.pair("42")
        ch.set_hooks(lambda pid, text, done, *extra: (_ for _ in ()).throw(RuntimeError("No model is connected. Connect one in Settings → Models.")),
                     lambda: self.projects)
        self.assertEqual(ch.handle_inbound("telegram", "42", "Ana", "hi"), "No model is connected. Connect one in Settings → Models.")

    def test_status_reads_the_plan(self):
        self.pair("42")
        plans.set_dates("quick", "2026-01-01", "2026-06-30")
        plans.add_item("quick", "task", "Pilot", due="2020-01-01")
        text = ch.handle_inbound("telegram", "42", "Ana", "进度")
        self.assertIn("总进度 0%", text)
        self.assertIn("逾期：Pilot", text)
        self.assertIn("运行中的任务：0 个", text)

    def test_unpair_stops_the_chat(self):
        self.pair("42")
        self.assertIn("已取消", ch.handle_inbound("telegram", "42", "Ana", "/unpair"))
        self.assertEqual(ch.handle_inbound("telegram", "42", "Ana", "hi"), ch.UNPAIRED_REPLY)

    def test_pushes_reach_each_paired_chat_and_each_group_bot_once(self):
        self.pair("42")
        self.pair("43")
        self.pair("oc_1", provider="feishu")
        ch.save_provider("telegram", token=TOKEN, enabled=True)
        ch.save_provider("feishu", webhook=HOOK, enabled=True)
        with mock.patch.object(ch, "_call", return_value={"ok": True, "code": 0}) as call:
            sent = ch.push("hello")
        self.assertEqual(sent, 3)  # two Telegram chats, and the Feishu group bot once
        self.assertEqual(sum(1 for c in call.call_args_list if c.args[1] == HOOK), 1)

    def test_a_finished_task_is_announced_with_its_title(self):
        self.pair("42")
        ch.save_provider("telegram", token=TOKEN, enabled=True)
        db = notes._connect()
        db.execute("INSERT INTO conversations (id, title, created, updated) VALUES ('c1', 't', 0, 0)")
        db.execute("INSERT INTO tasks (id, conversation_id, prompt, created, status) VALUES ('t1', 'c1', 'Summarise the ELN export', 0, 'running')")
        db.commit()
        db.close()
        with mock.patch.object(ch, "push") as push:
            ch.task_finished("t1", "done")
            self.assertTrue(wait_for(lambda: push.called))
        self.assertIn("Summarise the ELN export", push.call_args.args[0])
        self.assertIn("任务完成", push.call_args.args[0])

    def test_the_telegram_poll_answers_messages_and_moves_the_offset(self):
        ch.save_provider("telegram", token=TOKEN, enabled=True)
        self.pair("42")
        updates = [
            {"update_id": 900, "message": {"chat": {"id": 42, "first_name": "Ana"}, "text": "status?"}},
            {"update_id": 901, "message": {"chat": {"id": 42}, "photo": []}},
        ]
        with mock.patch.object(ch, "_telegram_updates", return_value=updates) as upd, mock.patch.object(ch, "_call", return_value={"ok": True}) as call:
            handled = ch.poll_once()
        self.assertEqual(handled, 1)
        self.assertEqual(upd.call_args.args[1], 0)
        self.assertEqual(ch._read()["providers"]["telegram"]["offset"], 902)
        self.assertEqual(call.call_args.kwargs["json"]["text"], "[quick] status?")

    def test_the_poll_does_nothing_while_telegram_is_off(self):
        ch.save_provider("telegram", token=TOKEN, enabled=False)
        self.assertEqual(ch.poll_once(), -1)

    def test_feishu_events_need_the_verify_token_and_answer_the_address_check(self):
        ch.save_provider("feishu", webhook=HOOK, verify_token="v-secret-1", enabled=True)
        self.assertEqual(ch.feishu_event({"challenge": "abc"}), {"challenge": "abc"})
        with self.assertRaises(PermissionError):
            ch.feishu_event({"token": "wrong", "header": {"event_type": "im.message.receive_v1"}})
        body = {
            "header": {"event_type": "im.message.receive_v1", "token": "v-secret-1"},
            "event": {"message": {"chat_id": "oc_9", "content": json.dumps({"text": "进度"})}},
        }
        with mock.patch.object(ch, "_feishu_reply") as reply:
            self.assertEqual(ch.feishu_event(body), {})
            self.assertTrue(wait_for(lambda: reply.called))
        self.assertEqual(reply.call_args.args[:2], ("oc_9", "进度"))

    def test_a_feishu_group_bot_with_signing_gets_a_timestamp_and_sign(self):
        self.pair("oc_1", provider="feishu")
        ch.save_provider("feishu", webhook=HOOK, secret="sign-secret-1", enabled=True)
        with mock.patch.object(ch, "_call", return_value={"code": 0}) as call:
            ch.push("hello")
        body = call.call_args.kwargs["json"]
        self.assertEqual(body["msg_type"], "text")
        self.assertEqual(body["content"], {"text": "hello"})
        expected = ch._feishu_sign("sign-secret-1", int(body["timestamp"]))["sign"]
        self.assertEqual(body["sign"], expected)
        self.assertTrue(body["timestamp"].isdigit())

    def test_a_feishu_app_replies_in_the_chat_the_message_came_from(self):
        ch._feishu_token.clear()
        ch.save_provider("feishu", app_id="cli_test", app_secret="app-secret-1", enabled=True)

        def fake_call(method, url, provider, timeout=20, **kw):
            if "tenant_access_token" in url:
                return {"code": 0, "tenant_access_token": "t-1", "expire": 7200}
            return {"code": 0, "data": {}}

        with mock.patch.object(ch, "_call", side_effect=fake_call) as call:
            ch._reply("feishu", "oc_chat_9", "进度正常")
            ch._reply("feishu", "oc_chat_9", "再一条")  # the token is reused
        urls = [c.args[1] for c in call.call_args_list]
        self.assertEqual(sum("tenant_access_token" in u for u in urls), 1)
        sends = [c for c in call.call_args_list if "im/v1/messages" in c.args[1]]
        self.assertEqual(len(sends), 2)
        self.assertEqual(sends[0].kwargs["headers"], {"Authorization": "Bearer t-1"})
        self.assertEqual(sends[0].kwargs["json"]["receive_id"], "oc_chat_9")
        self.assertEqual(json.loads(sends[0].kwargs["json"]["content"]), {"text": "进度正常"})
        self.assertEqual(ch._read()["errors"], {})

    def test_a_long_connection_text_message_is_answered_in_its_chat(self):
        self.pair("oc_long", provider="feishu")
        ch.save_provider("feishu", app_id="cli_test", app_secret="app-secret-1", enabled=True)
        with mock.patch.object(ch, "_feishu_reply") as reply:
            ch.feishu_message("oc_long", "text", json.dumps({"text": "进度"}))
            self.assertTrue(wait_for(lambda: reply.called))
            ch.feishu_message("oc_long", "image", "{}")  # not text: nothing is answered
            ch.feishu_message("", "text", json.dumps({"text": "x"}))  # no chat: nothing is answered
        self.assertEqual(reply.call_count, 1)
        self.assertEqual(reply.call_args.args[:2], ("oc_long", "进度"))

    def test_app_credentials_are_only_for_feishu(self):
        with self.assertRaisesRegex(ValueError, "Only Feishu"):
            ch.save_provider("telegram", app_id="x", app_secret="y")

    def test_the_test_message_reports_what_each_app_said(self):
        ch.save_provider("wecom", webhook=WECOM, enabled=True)
        ch.save_provider("telegram", token=TOKEN, enabled=True)
        with mock.patch.object(ch, "_call", return_value={"errcode": 0, "ok": True}):
            out = ch.send_test()
        self.assertEqual(out["results"]["wecom"], "ok")
        self.assertIn("配对", out["results"]["telegram"])

    def test_a_failed_request_does_not_show_its_address(self):
        url = f"https://api.telegram.org/bot{TOKEN}/getUpdates"
        with mock.patch.object(ch.requests, "request", side_effect=ch.requests.ConnectionError(url)):
            with self.assertRaises(RuntimeError) as cm:
                ch._call("GET", url, "telegram")
        self.assertEqual(str(cm.exception), "Could not reach Telegram")
        self.assertNotIn(TOKEN, str(cm.exception))


if __name__ == "__main__":
    unittest.main()
