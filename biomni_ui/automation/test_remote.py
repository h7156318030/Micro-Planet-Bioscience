"""Remote runs over ssh (biomni_ui/remote.py): the profiles, the ssh command they make, and a job that runs on a host.

The ssh client itself is not run here: a job's ssh command is replaced by a Python command that prints the arguments it would have
given ssh, so the tests need no host and no key. Profiles are kept in a temporary file, not in ui_data."""

import json
import shlex
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from biomni_ui.automation import jobs, remote


def wait_done(job_id, seconds=20):
    deadline = time.time() + seconds
    while time.time() < deadline:
        job = jobs.get(job_id)
        if job and job["status"] != "running":
            return job
        time.sleep(0.2)
    raise AssertionError("the job did not end")


class CommandForHost(unittest.TestCase):
    def test_the_ssh_command_is_batch_mode_with_the_port_key_and_a_quoted_remote_command(self):
        profile = {"user": "lab", "host": "cluster.example.org", "port": 2222, "key_file": "C:/keys/id_ed25519", "base_dir": "~/proj"}
        args = remote.command_for(profile, "python run.py --name 'a b'")
        self.assertEqual(args[0], remote.ssh_exe())
        self.assertIn("BatchMode=yes", args)
        self.assertEqual(args[args.index("-p") + 1], "2222")
        self.assertEqual(args[args.index("-i") + 1], "C:/keys/id_ed25519")
        self.assertEqual(args[-2], "lab@cluster.example.org")
        # the remote side reads one string: it splits it into the shell and its script, as shlex does here
        shell, flag, script = shlex.split(args[-1])
        self.assertEqual((shell, flag), ("bash", "-lc"))
        self.assertEqual(script, "cd ~/proj && python run.py --name 'a b'")  # the leading ~ is left for the remote shell to expand

    def test_the_default_port_and_no_key_add_no_options(self):
        args = remote.command_for({"user": "u", "host": "h", "port": 22, "key_file": "", "base_dir": "~"}, "true")
        self.assertNotIn("-p", args)
        self.assertNotIn("-i", args)
        self.assertIn("cd ~", args[-1])

    def test_a_folder_with_spaces_is_quoted(self):
        args = remote.command_for({"user": "u", "host": "h", "port": 22, "key_file": "", "base_dir": "/data/my run"}, "ls")
        self.assertEqual(shlex.split(args[-1])[2], "cd '/data/my run' && ls")


class HostProfiles(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self._tmp.cleanup)
        patcher = mock.patch.object(remote, "HOSTS_FILE", Path(self._tmp.name) / "remote_hosts.json")
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_a_profile_is_saved_listed_found_and_deleted(self):
        saved = remote.save_host({"name": "Lab cluster", "host": "cluster.example.org", "user": "lab", "port": 22})
        self.assertEqual(len(saved["id"]), 8)
        self.assertEqual([h["name"] for h in remote.list_hosts()], ["Lab cluster"])
        self.assertEqual(remote.get_host(saved["id"])["host"], "cluster.example.org")
        self.assertTrue(remote.delete_host(saved["id"]))
        self.assertEqual(remote.list_hosts(), [])
        self.assertFalse(remote.delete_host(saved["id"]))

    def test_a_key_file_must_exist_and_its_contents_are_never_stored(self):
        key = Path(self._tmp.name) / "id_ed25519"
        key.write_text("PRIVATE KEY MATERIAL", encoding="utf-8")
        saved = remote.save_host({"name": "a", "host": "h.example.org", "user": "u", "key_file": str(key)})
        self.assertEqual(saved["key_file"], str(key))
        stored = Path(remote.HOSTS_FILE).read_text(encoding="utf-8")
        self.assertNotIn("PRIVATE KEY MATERIAL", stored)
        with self.assertRaises(ValueError):
            remote.save_host({"name": "b", "host": "h.example.org", "user": "u", "key_file": str(key) + ".missing"})

    def test_bad_fields_are_refused_with_the_reason(self):
        bad = [
            {"name": "x", "host": "bad host", "user": "u"},
            {"name": "x", "host": "-oProxyCommand=evil", "user": "u"},
            {"name": "x", "host": "h", "user": "u; rm -rf ~"},
            {"name": "x", "host": "h", "user": "u", "port": 70000},
            {"name": "x", "host": "h", "user": "u", "port": "abc"},
            {"name": "bad\nname", "host": "h", "user": "u"},
            {"name": "x", "host": "h", "user": "u", "base_dir": "line\nbreak"},
        ]
        for body in bad:
            with self.subTest(body=body), self.assertRaises(ValueError):
                remote.save_host(body)
        self.assertEqual(remote.list_hosts(), [])

    def test_the_file_on_disk_is_plain_json_with_the_profiles(self):
        remote.save_host({"name": "a", "host": "h.example.org", "user": "u"})
        rows = json.loads(Path(remote.HOSTS_FILE).read_text(encoding="utf-8"))["hosts"]
        self.assertEqual(rows[0]["user"], "u")


class JobOnAHost(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self._tmp.cleanup)
        self.work = Path(self._tmp.name) / "conv"
        self.work.mkdir()
        for p in (
            mock.patch.object(jobs, "JOBS", Path(self._tmp.name) / "jobs"),
            mock.patch.object(remote, "HOSTS_FILE", Path(self._tmp.name) / "remote_hosts.json"),
        ):
            p.start()
            self.addCleanup(p.stop)

    def test_a_refused_command_is_not_sent_to_a_host(self):
        host = remote.save_host({"name": "lab", "host": "h.example.org", "user": "u"})
        # the tier comes from the saved preferences: a missing file means the default tier (auto), as on a new install
        with mock.patch("biomni_ui.agent.action_rules.PREFS", Path(self._tmp.name) / "no-prefs.json"), self.assertRaises(jobs.Refused):
            jobs.start("git push origin main", self.work, host=host)
        self.assertEqual(jobs.listing(), [])

    def test_the_command_goes_to_the_host_and_the_job_records_it(self):
        host = remote.save_host({"name": "lab", "host": "h.example.org", "user": "u", "base_dir": "~/proj"})

        real_command_for = remote.command_for

        def as_probe(profile, command):
            # the real ssh arguments (without the ssh program), handed to a Python command that prints them instead of connecting
            real = real_command_for(profile, command)
            return [sys.executable, "-c", "import sys; print('ARGS', sys.argv[1:])", *real[1:]]

        with mock.patch.object(remote, "command_for", side_effect=as_probe):
            job = jobs.start("echo hello-host", self.work, title="on the lab", host=host)
            done = wait_done(job["id"])
        self.assertEqual(job["host"], "lab")
        self.assertEqual(done["status"], "done")
        log = done["log"]
        self.assertIn("BatchMode=yes", log)
        self.assertIn("u@h.example.org", log)
        self.assertIn("cd ~/proj", log)
        self.assertIn("echo hello-host", log)


if __name__ == "__main__":
    unittest.main()
