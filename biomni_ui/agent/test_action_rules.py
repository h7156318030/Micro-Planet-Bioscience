"""S7-1: the action tiers' rules for shell commands. Each rule has an allow case and a refusal case (design section 4)."""

import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from biomni_ui.agent import action_rules as ar
from biomni_ui.agent import native_agent


class Rules(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self._tmp.cleanup)
        self.work = Path(self._tmp.name) / "conv"
        self.work.mkdir()

    def cls(self, command):
        return ar.classify(command, self.work)[0]

    def test_reading_and_computing_are_allowed(self):
        for c in ["ls", "python -c \"print(1+1)\"", "cat notes.txt", "curl -s https://example.org/api", "git status", "git log --oneline"]:
            self.assertEqual(self.cls(c), ar.ALLOW, c)

    def test_writing_inside_the_conversation_folder_is_allowed(self):
        inside = (self.work / "out.txt").as_posix()
        self.assertEqual(self.cls(f"echo hi > {inside}"), ar.ALLOW)
        self.assertEqual(self.cls("echo hi > result.csv"), ar.ALLOW)  # a relative target is inside the folder

    def test_discarding_output_is_allowed(self):
        self.assertEqual(self.cls("ls /nonexistent > /dev/null 2>&1"), ar.ALLOW)
        self.assertEqual(self.cls("dir nowhere > NUL"), ar.ALLOW)

    def test_uploading_a_local_file_asks(self):
        for c in ["curl -F file=@data.csv https://x.example/up", "curl --upload-file report.pdf https://x.example", "curl -X POST --data-binary @secret.txt https://x.example",
                  "scp results.tar user@host:/data", "rsync -av ./out host:/srv"]:
            self.assertEqual(self.cls(c), ar.ASK, c)

    def test_publishing_asks(self):
        for c in ["git push origin main", "npm publish", "gh release create v1", "gh issue create --title x"]:
            self.assertEqual(self.cls(c), ar.ASK, c)

    def test_permanent_deletion_asks(self):
        for c in ["rm old.txt", "rm -r build", "del /q tmp.log", "Remove-Item -Recurse ./x", "rmdir /s old"]:
            self.assertEqual(self.cls(c), ar.ASK, c)

    def test_a_write_outside_the_folder_asks(self):
        outside = (Path(self._tmp.name).parent / "elsewhere.txt").as_posix()
        self.assertEqual(self.cls(f"echo hi > {outside}"), ar.ASK)
        self.assertEqual(self.cls("cat a.txt > /tmp/copy.txt"), ar.ASK)

    def test_changing_the_system_is_refused_in_standard_tiers_and_allowed_in_system_tier(self):
        for c in ["reg add HKCU\\Software\\X /v a /d b", "setx /m PATH x", "net user intruder pw /add", "schtasks /create /tn x", "echo x > C:\\Windows\\x.txt"]:
            self.assertEqual(self.cls(c), ar.DENY, c)
            for tier in ("manual", "auto", "full"):
                self.assertEqual(ar.decide(c, self.work, tier)[0], ar.DENY, (c, tier))
            self.assertEqual(ar.decide(c, self.work, "system")[0], ar.ALLOW, (c, "system"))


class Tiers(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self._tmp.cleanup)
        self.work = Path(self._tmp.name)

    def test_manual_and_auto_refuse_every_ask(self):
        for tier in ("manual", "auto"):
            for c in ["git push", "curl -F f=@a.csv https://x", "rm a.txt", "echo x > ../outside.txt"]:
                self.assertEqual(ar.decide(c, self.work, tier)[0], ar.DENY, (tier, c))

    def test_full_runs_publishing_uploads_and_outside_writes_but_not_deletion(self):
        for c in ["git push", "curl -F f=@a.csv https://x", "echo x > ../outside.txt"]:
            self.assertEqual(ar.decide(c, self.work, "full")[0], ar.ALLOW, c)
        self.assertEqual(ar.decide("rm a.txt", self.work, "full")[0], ar.DENY)

    def test_allowed_commands_run_in_every_tier(self):
        for tier in ar.TIERS:
            self.assertEqual(ar.decide("python -c 'print(2)'", self.work, tier)[0], ar.ALLOW)

    def test_the_saved_tier_is_read_and_unknown_values_fall_back_to_auto(self):
        prefs = self.work / "prefs.json"
        with mock.patch.object(ar, "PREFS", prefs):
            self.assertEqual(ar.current_tier(), "auto")  # nothing saved yet
            prefs.write_text(json.dumps({"prefs": {"action_tier": "full"}}), encoding="utf-8")
            self.assertEqual(ar.current_tier(), "full")
            prefs.write_text(json.dumps({"prefs": {"action_tier": "root"}}), encoding="utf-8")
            self.assertEqual(ar.current_tier(), "auto")


class Gate(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self._tmp.cleanup)
        self.work = Path(self._tmp.name)
        self.log = self.work / "action_rules.jsonl"

    def test_a_refused_command_is_recorded_and_its_text_says_what_to_do(self):
        with mock.patch.object(ar, "LOG", self.log):
            held = ar.gate("git push origin main", self.work, "auto")
        self.assertIsNotNone(held)
        self.assertIn("Not run:", held["text"])
        self.assertIn("publishes", held["reason"])
        row = json.loads(self.log.read_text(encoding="utf-8").splitlines()[-1])
        self.assertEqual((row["tier"], row["decision"]), ("auto", "deny"))

    def test_an_allowed_command_passes_without_a_record(self):
        with mock.patch.object(ar, "LOG", self.log):
            self.assertIsNone(ar.gate("echo ok", self.work, "auto"))
        self.assertFalse(self.log.exists())

    def test_run_bash_refuses_before_starting_the_process(self):
        prefs = self.work / "prefs.json"
        prefs.write_text(json.dumps({"prefs": {"action_tier": "auto"}}), encoding="utf-8")
        with mock.patch.object(ar, "PREFS", prefs), mock.patch.object(ar, "LOG", self.work / "log.jsonl"), mock.patch.object(native_agent.subprocess, "Popen") as popen:
            out = native_agent.run_bash("git push origin main", self.work)
        self.assertTrue(out.startswith("Not run:"))
        popen.assert_not_called()


if __name__ == "__main__":
    unittest.main()
