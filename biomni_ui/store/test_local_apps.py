"""Local apps: found, added, removed, mounted on a project; started for real by a command in words (here the start is replaced by a recorder)."""

import tempfile
import unittest
from pathlib import Path
from unittest import mock

from biomni_ui.store import local_apps, notes

SYSTEM = [
    {"name": "酷我音乐", "path": r"D:\Program Files (x86)\kuwo\kuwomusic\9.6.0.0_W1\bin\kwmusic.exe", "kind": "exe"},
    {"name": "Word", "path": "Microsoft.Office.WINWORD.EXE.15", "kind": "shell"},
    {"name": "Notepad", "path": "Microsoft.WindowsNotepad_8wekyb3d8bbwe!App", "kind": "shell"},
]


class Base(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self._saved = notes.STORE
        notes.STORE = Path(self._tmp.name) / "app.db"
        self.started = []
        self.addCleanup(self.cleanup)

    def cleanup(self):
        notes.STORE = self._saved
        self._tmp.cleanup()

    def scan(self, found=SYSTEM):
        with mock.patch.object(local_apps, "scan_system", return_value=found):
            return local_apps.refresh()

    def by_name(self, name):
        return next(a for a in local_apps.listing("p1") if a["name"] == name)

    def mount_all(self, project="p1"):
        for a in local_apps.listing(project):
            local_apps.mount(project, a["id"])

    def say(self, text, project="p1"):
        return local_apps.command(text, project, starter=lambda app, extra=None: self.started.append((app["path"], app.get("kind"), extra)))


class Finding(Base):
    def test_the_scan_adds_new_apps_and_keeps_what_the_user_added(self):
        self.assertEqual(self.scan(), {"found": 3, "added": 3, "removed": 0})
        added = local_apps.add("我的工具", str(Path(self._tmp.name)))
        self.assertEqual(added["source"], "manual")
        self.assertEqual(self.scan(), {"found": 3, "added": 0, "removed": 0})  # again: nothing new
        self.assertEqual(self.scan(SYSTEM[:1]), {"found": 1, "added": 0, "removed": 2})  # two apps were uninstalled
        names = {a["name"] for a in local_apps.listing("p1")}
        self.assertEqual(names, {"酷我音乐", "我的工具"})  # the one added by hand stays

    def test_an_app_that_is_mounted_is_not_dropped_when_the_scan_no_longer_sees_it_and_an_empty_scan_removes_nothing(self):
        self.scan()
        local_apps.mount("p1", self.by_name("Word")["id"])
        self.scan(SYSTEM[:1])
        self.assertIn("Word", {a["name"] for a in local_apps.listing("p1")})
        self.scan([])  # the scan failed or this is not Windows
        self.assertEqual(len(local_apps.listing("p1")), 2)

    def test_adding_by_hand_checks_the_input(self):
        for name, path in (("", "x"), ("n", ""), ("n", str(Path(self._tmp.name) / "nope.exe"))):
            with self.assertRaises(ValueError):
                local_apps.add(name, path)
        a = local_apps.add("酷我（地址）", "kuwo://openapi/searchandplay?name=x")
        self.assertEqual(a["kind"], "url")
        with self.assertRaises(ValueError):
            local_apps.add("again", "kuwo://openapi/searchandplay?name=x")  # the same address twice

    def test_delete_takes_its_mounts_with_it(self):
        self.scan()
        app = self.by_name("Word")
        local_apps.mount("p1", app["id"])
        self.assertTrue(local_apps.delete(app["id"]))
        self.assertFalse(local_apps.delete(app["id"]))
        self.assertEqual([a["name"] for a in local_apps.mounted("p1")], [])


class Scanning(unittest.TestCase):
    def test_entries_that_are_not_apps_are_left_out(self):
        listing = [{"Name": "Word", "AppID": "Microsoft.Office.WINWORD.EXE.15"}, {"Name": "Git FAQs (Frequently Asked Questions)", "AppID": "https://github.com/x/wiki/FAQ"},
                   {"Name": "EULA", "AppID": r"{6D80}\Winaero Tweaker\Winaero EULA.txt"}, {"Name": "卸载 酷我", "AppID": r"D:\kuwo\uninst.exe"},
                   {"Name": "LibreOffice (故障排查模式)", "AppID": "TheDocumentFoundation.LibreOffice.SafeMode"}, {"Name": "酷我音乐", "AppID": r"D:\kuwo\kwmusic.exe"}]
        with mock.patch.object(local_apps, "_powershell", return_value=__import__("json").dumps(listing)), mock.patch.object(local_apps.os, "name", "nt"):
            names = [a["name"] for a in local_apps.scan_system()]
        self.assertEqual(names, ["Word", "酷我音乐"])


class Mounting(Base):
    def test_an_app_belongs_to_the_projects_it_is_mounted_on(self):
        self.scan()
        word = self.by_name("Word")
        local_apps.mount("p1", word["id"])
        self.assertEqual([a["name"] for a in local_apps.mounted("p1")], ["Word"])
        self.assertEqual(local_apps.mounted("p2"), [])
        local_apps.mount("p1", word["id"], False)
        self.assertEqual(local_apps.mounted("p1"), [])
        self.assertFalse(local_apps.mount("p1", "no-such-app"))

    def test_a_command_starts_nothing_that_is_not_mounted(self):
        self.scan()
        r = self.say("打开酷我音乐")
        self.assertFalse(r["ok"])
        self.assertIn("No app is mounted", r["message"])
        local_apps.mount("p1", self.by_name("Word")["id"])
        r = self.say("打开酷我音乐放首周杰伦的歌")
        self.assertFalse(r["ok"])
        self.assertIn("Mounted on this project: Word", r["message"])
        self.assertEqual(self.started, [])


class Commands(Base):
    def setUp(self):
        super().setUp()
        self.scan()
        self.mount_all()

    def test_open_an_app(self):
        r = self.say("打开 Word")
        self.assertEqual((r["ok"], r["app"], r["action"]), (True, "Word", "open"))
        self.assertEqual(self.started, [("Microsoft.Office.WINWORD.EXE.15", "shell", None)])
        self.assertEqual(self.by_name("Word")["uses"], 1)

    def test_open_the_music_app_and_play_a_singer(self):
        r = self.say("打开酷我音乐放首周杰伦的歌")
        self.assertEqual((r["ok"], r["app"], r["action"]), (True, "酷我音乐", "play"))
        self.assertEqual(self.started, [("kuwo://openapi/searchandplay?name=%E5%91%A8%E6%9D%B0%E4%BC%A6", "url", None)])
        self.assertIn("周杰伦", r["message"])

    def test_other_ways_of_saying_it(self):
        for text, query in (("请打开酷我音乐，播放周杰伦的歌曲", "周杰伦"), ("启动酷我音乐 来一首晴天", "晴天"), ("打开酷我音乐并播放一首 稻香", "稻香"), ("打开酷我放首七里香", "七里香")):
            self.started.clear()
            r = self.say(text)
            self.assertEqual(r["action"], "play", text)
            self.assertIn(query, self.started[0][0].replace("%E5%91%A8%E6%9D%B0%E4%BC%A6", "周杰伦") if False else __import__("urllib.parse").parse.unquote(self.started[0][0]), text)

    def test_only_open_when_the_app_cannot_play(self):
        r = self.say("打开记事本放首周杰伦的歌")  # Notepad does not play music
        self.assertEqual(r["action"], "open")
        self.assertEqual(self.started[0][0], "Microsoft.WindowsNotepad_8wekyb3d8bbwe!App")

    def test_open_a_file_with_an_app(self):
        doc = Path(self._tmp.name) / "论文.docx"
        doc.write_bytes(b"x")
        r = self.say(f"用 Word 打开 {doc}")
        self.assertEqual((r["ok"], r["action"]), (True, "open_file"))
        self.assertEqual(self.started, [("Microsoft.Office.WINWORD.EXE.15", "shell", [str(doc)])])
        r = self.say(f"用 Word 打开 {doc.parent / 'nope.docx'}")
        self.assertFalse(r["ok"])
        self.assertIn("There is no file", r["message"])

    def test_open_word_and_type_a_word(self):
        r = self.say("打开word，输入hello")
        self.assertEqual((r["ok"], r["app"], r["action"]), (True, "Word", "type"))
        self.assertIn("hello", r["message"])
        self.assertEqual(self.started[0][0], "Microsoft.Office.WINWORD.EXE.15")
        self.started.clear()
        r = self.say("打开Word并输入 “你好，世界”")
        self.assertEqual(r["action"], "type")
        self.assertIn("你好，世界", r["message"])

    def test_the_apps_that_can_type_and_the_one_that_plays(self):
        self.assertIn("type", local_apps.actions_of("Word"))
        self.assertIn("play", local_apps.actions_of("酷我音乐"))
        self.assertEqual(local_apps.office_of("Word"), "word")
        self.assertEqual(local_apps.office_of("Excel"), "excel")
        self.assertIsNone(local_apps.office_of("Notepad"))

    def test_the_agent_is_told_how_to_mount_an_app_that_is_not_mounted(self):
        local_apps.mount("p1", self.by_name("Word")["id"], False)
        said = local_apps.agent_act("p1", {"app": "Word", "action": "type", "text": "hello"})
        self.assertIn("No app called", said)
        self.assertIn("mounts apps on the page Resource center", said.replace("The user mounts apps on", "mounts apps on") if False else said)

    def test_nothing_typed_and_nothing_understood(self):
        self.assertFalse(self.say("   ")["ok"])
        self.assertFalse(self.say("今天天气怎么样")["ok"])
        self.assertEqual(self.started, [])

    def test_the_agent_tool_follows_the_same_mounts(self):
        said = local_apps.agent_act("p1", {"app": "酷我", "action": "play", "query": "周杰伦"}) if False else None
        with mock.patch.object(local_apps, "_spawn", side_effect=lambda app, extra=None: self.started.append(app["path"])):
            said = local_apps.agent_act("p1", {"app": "酷我音乐", "action": "play", "query": "周杰伦"})
        self.assertIn("sent it the request to search for", said)
        self.assertIn("cannot confirm", said)  # the app cannot be heard or seen from here: no claim that it played
        self.assertTrue(self.started[0].startswith("kuwo://openapi/searchandplay?name="))
        self.assertIn("No app called", local_apps.agent_act("p1", {"app": "微信", "action": "open"}))
        self.assertIn("No app called", local_apps.agent_act("p2", {"app": "Word", "action": "open"}))  # not mounted on that project
        self.assertIn("action must be", local_apps.agent_act("p1", {"app": "Word", "action": "close"}))  # closing is not offered


if __name__ == "__main__":
    unittest.main()
