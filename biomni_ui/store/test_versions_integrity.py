import hashlib
import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from biomni_ui.store import versions


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


class Base(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.dir = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def write(self, name: str, data: bytes) -> Path:
        p = self.dir / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data)
        return p


class Verify(Base):
    def test_a_file_that_is_the_latest_version_is_the_same(self):
        p = self.write("results.csv", b"a,b\n1,2\n")
        versions.record(self.dir, p, "t1")
        row = versions.verify(self.dir)[0]
        self.assertEqual((row["status"], row["version"]), ("same", 1))
        self.assertEqual(row["disk_sha256"], row["recorded_sha256"])

    def test_two_edits_give_v1_and_v2_with_hashes_that_match_the_disk(self):
        p = self.write("results.csv", b"first")
        versions.record(self.dir, p, "t1")
        p.write_bytes(b"second")
        versions.record(self.dir, p, "t2")
        history = versions.versions_of(self.dir, "results.csv")
        self.assertEqual([v["version"] for v in history], [2, 1])
        self.assertEqual(history[0]["sha256"], sha(p.read_bytes()))
        self.assertEqual(history[1]["sha256"], sha(b"first"))
        self.assertEqual(versions.verify(self.dir)[0]["status"], "same")

    def test_a_file_edited_outside_the_app_is_changed(self):
        p = self.write("results.csv", b"first")
        versions.record(self.dir, p, "t1")
        p.write_bytes(b"edited by hand")
        row = versions.verify(self.dir)[0]
        self.assertEqual(row["status"], "changed")
        self.assertEqual(row["disk_sha256"], sha(b"edited by hand"))

    def test_a_deleted_file_is_missing_and_its_versions_stay(self):
        p = self.write("results.csv", b"first")
        versions.record(self.dir, p, "t1")
        p.unlink()
        self.assertEqual(versions.verify(self.dir)[0]["status"], "missing")
        self.assertEqual(len(versions.versions_of(self.dir, "results.csv")), 1)

    def test_a_lost_or_damaged_stored_copy_is_reported(self):
        p = self.write("a.csv", b"aaa")
        versions.record(self.dir, p, "t1")
        blob = versions.blob_path(self.dir, sha(b"aaa"))
        blob.write_bytes(b"damaged")
        self.assertEqual(versions.verify(self.dir)[0]["status"], "blob_corrupt")
        blob.unlink()
        self.assertEqual(versions.verify(self.dir)[0]["status"], "blob_missing")

    def test_verify_changes_nothing(self):
        p = self.write("results.csv", b"first")
        versions.record(self.dir, p, "t1")
        p.write_bytes(b"edited")
        versions.verify(self.dir)
        self.assertEqual(len(versions.versions_of(self.dir, "results.csv")), 1)
        self.assertEqual(p.read_bytes(), b"edited")


class WhileBeingWritten(Base):
    """A file that changes while it is being copied must not be stored under the hash of an earlier moment (found on real data: a log that was
    still being written had a stored copy that did not match its recorded hash)."""

    def test_the_stored_copy_always_matches_the_recorded_hash_even_if_the_file_changes_during_the_copy(self):
        p = self.write("encode.log", b"line 1\n")
        real_copy = versions.shutil.copyfile

        def copy_then_the_writer_appends(src, dst):
            result = real_copy(src, dst)
            Path(src).write_bytes(b"line 1\nline 2 appended after the copy\n")  # the writer gets in right after the copy
            return result

        with mock.patch.object(versions.shutil, "copyfile", side_effect=copy_then_the_writer_appends):
            version = versions.record(self.dir, p, "t1")
        self.assertEqual(version["sha256"], sha(b"line 1\n"))  # the hash of what was kept, not of what the file became
        self.assertEqual(versions.blob_path(self.dir, version["sha256"]).read_bytes(), b"line 1\n")
        self.assertEqual(versions.verify(self.dir)[0]["status"], "changed")  # and the later write is seen as a change, not as damage

    def test_no_temporary_copy_is_left_behind(self):
        p = self.write("a.csv", b"x")
        versions.record(self.dir, p, "t1")
        versions.record(self.dir, p, "t1")  # same content: nothing new
        self.assertEqual([b.name for b in (self.dir / "execution_trace" / "blobs").iterdir()], [sha(b"x")])


class TraceFolder(Base):
    def test_the_apps_own_run_record_is_not_reported_as_changed(self):
        trace = self.write("execution_trace/trace.ipynb", b"{}")
        versions.record(self.dir, trace, "t1")
        trace.write_bytes(b'{"cells": [1]}')
        self.assertEqual(versions.verify(self.dir), [])


class Sync(Base):
    def test_a_change_made_outside_the_app_becomes_a_version_with_that_reason(self):
        p = self.write("results.csv", b"first")
        versions.record(self.dir, p, "t1")
        p.write_bytes(b"edited by hand")
        made = versions.sync(self.dir)
        self.assertEqual([(m["path"], m["version"], m["reason"]) for m in made], [("results.csv", 2, "changed outside the app")])
        self.assertEqual(versions.verify(self.dir)[0]["status"], "same")
        self.assertEqual(versions.sync(self.dir), [])  # again: nothing new


class Adopt(Base):
    def test_files_without_history_get_version_one_and_nothing_on_disk_changes(self):
        a = self.write("de_genes.csv", b"gene,fc\nTP53,1.2\n")
        b = self.write("fig/volcano.png", b"\x89PNG\r\n\x1a\n" + b"\x00" * 10)
        old = 1_600_000_000
        os.utime(a, (old, old))
        before = {p: (p.read_bytes(), p.stat().st_mtime) for p in (a, b)}
        adopted = versions.adopt(self.dir)
        self.assertEqual(sorted(adopted), ["de_genes.csv", "fig/volcano.png"])
        first = versions.versions_of(self.dir, "de_genes.csv")[0]
        self.assertEqual((first["version"], first["task_id"]), (1, ""))
        self.assertAlmostEqual(first["time"], old, delta=2)  # dated by the file's own time, not by the migration
        self.assertIn("before versions were kept", first["reason"])
        self.assertEqual({p: (p.read_bytes(), p.stat().st_mtime) for p in (a, b)}, before)  # nothing moved, rewritten or touched
        self.assertTrue(a.exists() and b.exists())

    def test_running_it_again_adopts_nothing_new(self):
        self.write("a.csv", b"x")
        self.assertEqual(versions.adopt(self.dir), ["a.csv"])
        self.assertEqual(versions.adopt(self.dir), [])

    def test_a_file_that_already_has_history_is_left_alone(self):
        p = self.write("a.csv", b"x")
        versions.record(self.dir, p, "t1")
        p.write_bytes(b"y")  # changed since: adopt does not touch files with a history (sync is for that)
        self.assertEqual(versions.adopt(self.dir), [])
        self.assertEqual(len(versions.versions_of(self.dir, "a.csv")), 1)

    def test_the_trace_folder_itself_is_not_adopted(self):
        self.write("execution_trace/receipts/x.txt", b"receipt")
        self.write("report.md", b"# report")
        self.assertEqual(versions.adopt(self.dir), ["report.md"])

    def test_every_folder_is_done_and_a_bad_one_does_not_stop_the_rest(self):
        good1, good2, bad = self.dir / "c1", self.dir / "c2", self.dir / "c3"
        for d, name in ((good1, "a.csv"), (good2, "b.csv"), (bad, "c.csv")):
            d.mkdir()
            (d / name).write_bytes(b"data")
        real = versions.adopt

        def adopt(folder):
            if Path(folder).name == "c3":
                raise OSError("disk error")
            return real(folder)

        with mock.patch.object(versions, "adopt", side_effect=adopt):
            result = versions.migrate_all([good1, bad, good2])
        self.assertEqual(result, {"c1": ["a.csv"], "c3": ["error: OSError"], "c2": ["b.csv"]})


class Provenance(Base):
    RECEIPT = {"id": "r1", "tool": "python", "time": "2026-11-20 10:00:00", "arguments": "{\"code\": \"df.to_csv('a.csv')\"}", "result_sha256": "ab" * 32}

    def test_a_version_tied_to_a_receipt_names_the_exact_step(self):
        p = self.write("a.csv", b"x")
        version = versions.record(self.dir, p, "t1", receipt_id="r1")
        self.assertEqual(version["receipt_id"], "r1")
        found = versions.provenance(self.dir, "a.csv", 1, {"id": "t1", "prompt": "q"}, [], [self.RECEIPT, {**self.RECEIPT, "id": "r2"}])
        self.assertEqual(found["produced_by"]["tool"], "python")
        self.assertIn("a.csv", found["produced_by"]["arguments"])

    def test_without_a_receipt_nothing_is_invented(self):
        p = self.write("a.csv", b"x")
        versions.record(self.dir, p, "t1")
        found = versions.provenance(self.dir, "a.csv", 1, {"id": "t1", "prompt": "q"}, [], [self.RECEIPT])
        self.assertIsNone(found["produced_by"])


class InTheRunner(Base):
    def test_a_file_the_step_wrote_is_tied_to_its_receipt_but_a_file_only_named_is_not(self):
        from biomni_ui.agent.runner import Manager

        made = self.write("made.csv", b"new")
        named = self.write("named.csv", b"old")
        stub = SimpleNamespace(roots=[self.dir])
        task = SimpleNamespace(conversation_id="conv", id="t1")
        with mock.patch("biomni_ui.store.workdir.conversation_dir", return_value=self.dir), \
                mock.patch("biomni_ui.store.files.resolve", side_effect=lambda p, roots: Path(p)), \
                mock.patch("biomni_ui.store.files.describe", side_effect=lambda p: {"name": Path(p).name}):
            Manager._artifacts(stub, [str(made), str(named)], task, {"id": "r9"}, (str(made),))
        self.assertEqual(versions.versions_of(self.dir, "made.csv")[0].get("receipt_id"), "r9")
        self.assertNotIn("receipt_id", versions.versions_of(self.dir, "named.csv")[0])


if __name__ == "__main__":
    unittest.main()
