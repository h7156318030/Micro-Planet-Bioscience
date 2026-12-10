import io
import re
import tarfile
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from biomni_ui.automation import jobs, remote, slurm


class FakeCluster:
    """A stand-in for a Slurm cluster behind ssh: it answers sbatch, squeue, sacct, scontrol, scancel, tail, test, tar and sinfo the way they
    answer, keeps the job folders as files, and lets a test move a job from PENDING to RUNNING to a final state."""

    def __init__(self, accounting=True, scontrol=True):
        self.files: dict[str, bytes] = {}
        self.jobs: dict[str, dict] = {}
        self.next_id = 4200
        self.reachable = True
        self.accounting, self.scontrol = accounting, scontrol
        self.calls: list[tuple[str, bytes | None]] = []

    def __call__(self, host, command, input_bytes=None, timeout=60):
        self.calls.append((command, input_bytes))
        if not self.reachable:
            return 255, b"", "ssh: connect to host login.example port 22: Connection refused"
        out = lambda text="": (0, text.encode(), "")  # noqa: E731
        if m := re.fullmatch(r"mkdir -p (\S+) && cat > (\S+)/job\.sh", command):
            self.files[m.group(2) + "/job.sh"] = input_bytes or b""
            return out()
        if m := re.fullmatch(r"cd (\S+) && sbatch --parsable job\.sh", command):
            jid = str(self.next_id)
            self.next_id += 1
            self.jobs[jid] = {"folder": m.group(1), "state": "PENDING", "exit": "0:0"}
            return out(jid + "\n")
        if m := re.fullmatch(r"squeue -h -j (\d+) -o %T", command):
            job = self.jobs.get(m.group(1))
            return out(job["state"] + "\n" if job and job["state"] in ("PENDING", "RUNNING") else "")
        if m := re.fullmatch(r"sacct -j (\d+) -n -P -X -o State,ExitCode", command):
            job = self.jobs.get(m.group(1))
            if not self.accounting or not job:
                return 1, b"", "sacct: error: Slurm accounting storage is disabled"
            return out(f"{job['state']}|{job['exit']}\n")
        if m := re.fullmatch(r"scontrol show job (\d+)", command):
            job = self.jobs.get(m.group(1))
            if not self.scontrol or not job:
                return 1, b"", "slurm_load_jobs error: Invalid job id specified"
            return out(f"JobId={m.group(1)} JobState={job['state']} Reason=None ExitCode={job['exit']}\n")
        if m := re.fullmatch(r"test -s (\S+)/slurm-(\d+)\.log", command):
            return (0, b"", "") if self.files.get(f"{m.group(1)}/slurm-{m.group(2)}.log") else (1, b"", "")
        if m := re.fullmatch(r"test -f (\S+)/slurm-(\d+)\.log && tail -n (\d+) \1/slurm-\2\.log", command):
            data = self.files.get(f"{m.group(1)}/slurm-{m.group(2)}.log")
            return (0, b"\n".join(data.split(b"\n")[-int(m.group(3)):]), "") if data is not None else (1, b"", "")
        if m := re.fullmatch(r"scancel (\d+)", command):
            self.jobs[m.group(1)]["state"] = "CANCELLED"
            return out()
        if m := re.fullmatch(r"cd (\S+) && tar -czf - \.", command):
            buf = io.BytesIO()
            with tarfile.open(fileobj=buf, mode="w:gz") as tar:
                for path, data in self.files.items():
                    if path.startswith(m.group(1) + "/"):
                        info = tarfile.TarInfo("./" + path[len(m.group(1)) + 1:])
                        info.size = len(data)
                        tar.addfile(info, io.BytesIO(data))
            return 0, buf.getvalue(), ""
        if command == 'sinfo -h -o "%P|%a|%l|%D"':
            return out("cpu*|up|2-00:00:00|40\ngpu|up|1-00:00:00|4\n")
        raise AssertionError("the fake cluster does not know this command: " + command)

    def move(self, jid, state, exit_code="0:0", log=None):
        self.jobs[jid].update(state=state, exit=exit_code)
        if log is not None:
            self.files[f"{self.jobs[jid]['folder']}/slurm-{jid}.log"] = log.encode()


class Base(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.dir = Path(self._tmp.name)
        patchers = [mock.patch.object(jobs, "JOBS", self.dir / "jobs"), mock.patch.object(remote, "HOSTS_FILE", self.dir / "hosts.json")]
        for p in patchers:
            p.start()
            self.addCleanup(p.stop)
        self.cluster = FakeCluster()
        p = mock.patch.object(slurm, "ssh_run", self.cluster)
        p.start()
        self.addCleanup(p.stop)
        self.host = remote.save_host({"name": "hpc", "host": "login.example", "user": "ada", "base_dir": "~"})
        self.work = self.dir / "conversation"
        self.work.mkdir()

    def tearDown(self):
        self._tmp.cleanup()

    def submit(self, command="python analyse.py", **kw):
        return slurm.submit(self.host, command, self.work, "analysis", "conv1", **kw)


class Submit(Base):
    def test_the_script_goes_over_stdin_and_the_job_is_recorded(self):
        job = self.submit("python analyse.py --input data.csv", partition="gpu", time_limit="01:30:00", cpus=8, mem="32G", gpus=2, name="deseq")
        script = next(data for cmd, data in self.cluster.calls if cmd.endswith("/job.sh") and data).decode()
        for line in ("#SBATCH --job-name=deseq", "#SBATCH --partition=gpu", "#SBATCH --time=01:30:00", "#SBATCH --cpus-per-task=8", "#SBATCH --mem=32G", "#SBATCH --gres=gpu:2"):
            self.assertIn(line, script)
        self.assertTrue(script.rstrip().endswith("python analyse.py --input data.csv"))
        self.assertEqual((job["kind"], job["status"], job["slurm_id"], job["host"]), ("slurm", "queued", "4200", "hpc"))
        self.assertTrue(job["remote_dir"].startswith("~/biomni-jobs/"))
        self.assertEqual(jobs._read(job["id"])["slurm_id"], "4200")

    def test_the_command_never_appears_in_the_ssh_command_line(self):
        self.submit("echo 'it'\"'\"'s $(whoami)'")
        for cmd, _ in self.cluster.calls:
            self.assertNotIn("whoami", cmd)

    def test_options_that_are_not_set_are_left_out(self):
        script = slurm.build_script("hostname", "job")
        self.assertNotIn("--partition", script)
        self.assertNotIn("--gres", script)
        self.assertNotIn("--mem", script)

    def test_bad_options_are_refused_before_anything_is_sent(self):
        for kw in ({"partition": "gpu; rm -rf ~"}, {"time_limit": "soon"}, {"cpus": 0}, {"cpus": 9999}, {"mem": "lots"}, {"gpus": 99}, {"name": "a b"}, {"name": "x$(id)"}):
            with self.subTest(kw), self.assertRaises(ValueError):
                self.submit(**kw)
        self.assertEqual(self.cluster.calls, [])

    def test_the_action_rules_still_apply(self):
        with mock.patch("biomni_ui.agent.action_rules.current_tier", return_value="auto"), self.assertRaises(jobs.Refused):  # the tier is the researcher's own setting; fixed here
            self.submit("git push origin main")
        self.assertEqual(self.cluster.calls, [])

    def test_slurm_that_does_not_answer_with_a_number_is_an_error(self):
        def odd(host, command, input_bytes=None, timeout=60):
            return (0, b"queued somewhere\n", "") if "sbatch" in command else (0, b"", "")

        with mock.patch.object(slurm, "ssh_run", odd), self.assertRaises(slurm.SlurmError) as ctx:
            self.submit()
        self.assertIn("did not give a job number", str(ctx.exception))

    def test_an_unreachable_host_is_an_error_that_says_so(self):
        self.cluster.reachable = False
        with self.assertRaises(slurm.SlurmError) as ctx:
            self.submit()
        self.assertIn("Connection refused", str(ctx.exception))

    def test_a_host_without_slurm_says_so(self):
        def no_slurm(host, command, input_bytes=None, timeout=60):
            return (0, b"", "") if command.startswith("mkdir") else (127, b"", "bash: sbatch: command not found")

        with mock.patch.object(slurm, "ssh_run", no_slurm), self.assertRaises(slurm.SlurmError) as ctx:
            self.submit()
        self.assertIn("no Slurm commands", str(ctx.exception))


class Following(Base):
    def test_a_job_goes_from_queued_to_running_to_done(self):
        job = self.submit()
        self.assertEqual(slurm.refresh(job["id"], force=True)["status"], "queued")
        self.cluster.move("4200", "RUNNING")
        self.assertEqual(slurm.refresh(job["id"], force=True)["status"], "running")
        self.cluster.move("4200", "COMPLETED", "0:0", log="done\n")
        done = slurm.refresh(job["id"], force=True)
        self.assertEqual((done["status"], done["exit_code"], done["slurm_state"]), ("done", 0, "COMPLETED"))
        self.assertIsNotNone(done["ended"])

    def test_a_failed_job_keeps_its_exit_code(self):
        job = self.submit()
        self.cluster.move("4200", "FAILED", "2:0")
        failed = slurm.refresh(job["id"], force=True)
        self.assertEqual((failed["status"], failed["exit_code"]), ("failed", 2))

    def test_timeout_and_out_of_memory_count_as_failed(self):
        for state in ("TIMEOUT", "OUT_OF_MEMORY", "NODE_FAIL"):
            job = self.submit()
            self.cluster.move(job["slurm_id"], state, "0:1")
            self.assertEqual(slurm.refresh(job["id"], force=True)["status"], "failed", state)

    def test_without_accounting_the_state_comes_from_scontrol(self):
        self.cluster.accounting = False
        job = self.submit()
        self.cluster.move("4200", "COMPLETED")
        self.assertEqual(slurm.refresh(job["id"], force=True)["status"], "done")

    def test_a_job_the_scheduler_forgot_is_done_if_its_log_exists_else_unknown(self):
        self.cluster.accounting = self.cluster.scontrol = False
        job = self.submit()
        self.cluster.move("4200", "COMPLETED", log="finished\n")
        self.assertEqual(slurm.refresh(job["id"], force=True)["status"], "done")
        other = self.submit()
        self.cluster.move(other["slurm_id"], "COMPLETED")  # forgotten, and no log
        after = slurm.refresh(other["id"], force=True)
        self.assertEqual(after["status"], "queued")
        self.assertEqual(after["slurm_state"], "UNKNOWN")

    def test_a_lost_connection_is_not_read_as_an_unknown_job(self):
        job = self.submit()
        self.cluster.reachable = False
        with self.assertRaises(slurm.SlurmError):
            slurm.refresh(job["id"], force=True)
        self.assertEqual(jobs._read(job["id"])["status"], "queued")

    def test_a_status_asked_again_at_once_is_answered_from_the_record(self):
        job = self.submit()
        slurm.refresh(job["id"], force=True)
        calls = len(self.cluster.calls)
        slurm.refresh(job["id"])
        self.assertEqual(len(self.cluster.calls), calls)

    def test_a_finished_job_is_not_asked_about_again(self):
        job = self.submit()
        self.cluster.move("4200", "COMPLETED")
        slurm.refresh(job["id"], force=True)
        calls = len(self.cluster.calls)
        slurm.refresh(job["id"], force=True)
        self.assertEqual(len(self.cluster.calls), calls)

    def test_the_log_tail(self):
        job = self.submit()
        self.assertEqual(slurm.tail_log(job["id"]), "")
        self.cluster.move("4200", "RUNNING", log="\n".join(f"line {i}" for i in range(50)))
        tail = slurm.tail_log(job["id"], lines=3)
        self.assertEqual(tail.splitlines(), ["line 47", "line 48", "line 49"])

    def test_the_local_listing_does_not_call_a_cluster_job_lost(self):
        job = self.submit()
        jobs._write({**jobs._read(job["id"]), "status": "running"})
        self.assertEqual(jobs.listing()[0]["status"], "running")
        self.assertEqual(jobs.get(job["id"])["status"], "running")


class Cancelling(Base):
    def test_cancel_runs_scancel_and_records_it(self):
        job = self.submit()
        self.cluster.move("4200", "RUNNING")
        cancelled = slurm.cancel(job["id"])
        self.assertEqual(cancelled["status"], "cancelled")
        self.assertIn("scancel 4200", [c for c, _ in self.cluster.calls])
        self.assertEqual(self.cluster.jobs["4200"]["state"], "CANCELLED")

    def test_the_general_cancel_reaches_the_scheduler(self):
        job = self.submit()
        self.assertEqual(jobs.cancel(job["id"])["status"], "cancelled")
        self.assertIn("scancel 4200", [c for c, _ in self.cluster.calls])

    def test_a_finished_job_is_not_cancelled(self):
        job = self.submit()
        self.cluster.move("4200", "COMPLETED")
        slurm.refresh(job["id"], force=True)
        slurm.cancel(job["id"])
        self.assertNotIn("scancel 4200", [c for c, _ in self.cluster.calls])


class Results(Base):
    def test_the_job_folder_comes_back_next_to_the_conversation_files(self):
        job = self.submit()
        folder = self.cluster.jobs["4200"]["folder"]
        self.cluster.files[f"{folder}/results/de_genes.csv"] = b"gene,log2fc\nTP53,1.2\n"
        self.cluster.files[f"{folder}/report.txt"] = "结果".encode()
        self.cluster.move("4200", "COMPLETED", log="ok\n")
        fetched = slurm.fetch_results(job["id"])
        dest = self.work / "slurm-4200"
        self.assertEqual((dest / "results" / "de_genes.csv").read_bytes(), b"gene,log2fc\nTP53,1.2\n")
        self.assertEqual((dest / "report.txt").read_text(encoding="utf-8"), "结果")
        self.assertTrue((dest / "job.sh").exists())
        self.assertIn("results/de_genes.csv", fetched["results"]["files"])
        self.assertEqual(jobs._read(job["id"])["results"]["folder"], str(dest))

    def test_an_archive_with_a_path_outside_the_destination_is_refused(self):
        buf = io.BytesIO()
        with tarfile.open(fileobj=buf, mode="w:gz") as tar:
            info = tarfile.TarInfo("../escaped.txt")
            info.size = 3
            tar.addfile(info, io.BytesIO(b"bad"))
        dest = self.dir / "dest"
        with self.assertRaises(slurm.SlurmError):
            slurm._safe_extract(buf.getvalue(), dest)
        self.assertFalse((self.dir / "escaped.txt").exists())

    def test_links_inside_an_archive_are_skipped(self):
        buf = io.BytesIO()
        with tarfile.open(fileobj=buf, mode="w:gz") as tar:
            link = tarfile.TarInfo("shortcut")
            link.type, link.linkname = tarfile.SYMTYPE, "/etc/passwd"
            tar.addfile(link)
            info = tarfile.TarInfo("ok.txt")
            info.size = 2
            tar.addfile(info, io.BytesIO(b"ok"))
        written = slurm._safe_extract(buf.getvalue(), self.dir / "dest")
        self.assertEqual(written, ["ok.txt"])
        self.assertFalse((self.dir / "dest" / "shortcut").exists())

    def test_results_over_the_size_limit_are_refused(self):
        buf = io.BytesIO()
        with tarfile.open(fileobj=buf, mode="w:gz") as tar:
            info = tarfile.TarInfo("big.bin")
            info.size = 10
            tar.addfile(info, io.BytesIO(b"0123456789"))
        with mock.patch.object(slurm, "MAX_RESULT_BYTES", 5), self.assertRaises(slurm.SlurmError):
            slurm._safe_extract(buf.getvalue(), self.dir / "dest")


class Probe(Base):
    def test_partitions_are_listed(self):
        found = slurm.probe(self.host)
        self.assertTrue(found["ok"])
        self.assertEqual([(p["name"], p["default"], p["nodes"]) for p in found["partitions"]], [("cpu", True, "40"), ("gpu", False, "4")])

    def test_a_host_that_is_not_reachable_reports_why(self):
        self.cluster.reachable = False
        found = slurm.probe(self.host)
        self.assertFalse(found["ok"])
        self.assertIn("Connection refused", found["message"])


class WrongJob(Base):
    def test_a_job_that_is_not_a_cluster_job_is_not_found(self):
        with self.assertRaises(LookupError):
            slurm.refresh("deadbeef0000")
        local = {"id": "abc123abc123", "title": "t", "command": "c", "cwd": str(self.work), "status": "running", "started": time.time()}
        jobs._write(local)
        with self.assertRaises(LookupError):
            slurm.refresh("abc123abc123")

    def test_a_job_whose_host_was_removed_says_so(self):
        job = self.submit()
        remote.delete_host(self.host["id"])
        with self.assertRaises(slurm.SlurmError) as ctx:
            slurm.refresh(job["id"], force=True)
        self.assertIn("no longer set up", str(ctx.exception))


if __name__ == "__main__":
    unittest.main()
