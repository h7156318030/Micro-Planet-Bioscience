"""The audit export of a conversation: every event is in it, every file is listed with its SHA-256, a code step and its output sit side by
side, a result file the app keeps for itself is not copied, and the replay script is there."""

import hashlib
import json
import tempfile
import unittest
import zipfile
from io import BytesIO
from pathlib import Path
from unittest import mock

from biomni_ui.store import audit_export, files


def _conversation(root: Path, app_data: Path) -> dict:
    chart = root / "chart.png"
    chart.write_bytes(b"\x89PNG fake")
    secret = app_data / "prefs.json"
    secret.write_text("{}", encoding="utf-8")
    return {
        "id": "c1", "title": "Liver test", "created": 1794700000.0, "project_id": None,
        "tasks": [{
            "id": "t1", "prompt": "Plot @data.csv", "created": 1794700100.0, "status": "done",
            "events": [
                {"type": "llm", "seq": 0, "ts": 1794700101.0, "model": "gpt-6-luna", "effort": "high", "input_tokens": 1200, "output_tokens": 90,
                 "reasoning_tokens": 40, "cached_tokens": 0, "seconds": 2.5},
                {"type": "tools", "seq": 1, "tools": ["python"]},
                {"type": "code", "seq": 2, "language": "python", "code": "# Plot\nprint('plot')"},
                {"type": "observation", "seq": 3, "text": "saved", "files": [], "artifacts": [
                    {"name": "chart.png", "path": str(chart), "kind": "image"},
                    {"name": "prefs.json", "path": str(secret), "kind": "text"},
                ]},
                {"type": "answer", "seq": 4, "text": "The chart is saved."},
            ],
        }],
    }


class AuditExport(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.app_data = self.root / "ui_data"
        self.app_data.mkdir()
        patch = mock.patch.object(files, "APP_DATA", self.app_data)
        patch.start()
        self.addCleanup(patch.stop)
        self.zip_bytes = audit_export.build(_conversation(self.root, self.app_data), [self.root])
        self.z = zipfile.ZipFile(BytesIO(self.zip_bytes))
        self.names = set(self.z.namelist())
        self.manifest = json.loads(self.z.read("manifest.json"))

    def test_the_record_and_the_steps_are_all_there(self):
        for name in ("transcript.md", "events.jsonl", "manifest.json", "README.md", "replay.py", "steps/0001_task01_event0002.py", "outputs/0001_task01_event0002.txt"):
            self.assertIn(name, self.names)
        events = [json.loads(line) for line in self.z.read("events.jsonl").decode().splitlines()]
        self.assertEqual(len(events), 5)
        self.assertEqual(events[0]["task"], "t1")

    def test_the_manifest_gives_the_model_and_the_tokens_of_each_call(self):
        call = self.manifest["tasks"][0]["model_calls"][0]
        self.assertEqual((call["model"], call["effort"], call["input_tokens"], call["reasoning_tokens"]), ("gpt-6-luna", "high", 1200, 40))
        self.assertEqual(self.manifest["tasks"][0]["tools"], ["python"])
        self.assertEqual(self.manifest["tasks"][0]["named_files"], ["data.csv"])

    def test_every_file_in_the_zip_is_listed_with_its_sha256(self):
        for name, info in self.manifest["files"].items():
            data = self.z.read(name)
            self.assertEqual(info["sha256"], hashlib.sha256(data).hexdigest(), name)
            self.assertEqual(info["bytes"], len(data), name)

    def test_a_result_file_is_copied_but_the_apps_own_data_is_not(self):
        copied = [r for r in self.manifest["tasks"][0]["result_files"] if r["copied"]]
        refused = [r for r in self.manifest["tasks"][0]["result_files"] if not r["copied"]]
        self.assertEqual([r["name"] for r in copied], ["chart.png"])
        self.assertEqual([r["name"] for r in refused], ["prefs.json"])
        self.assertTrue(any(n.startswith("files/") and n.endswith("chart.png") for n in self.names))
        self.assertFalse(any("prefs.json" in n for n in self.names))

    def test_the_step_file_names_its_task_and_event(self):
        self.assertIn("# audit step 1: task t1, event 2", self.z.read("steps/0001_task01_event0002.py").decode())

    def test_the_replay_page_is_one_file_that_carries_the_record(self):
        page = self.z.read("replay.html").decode("utf-8")
        self.assertNotIn("<script src", page)  # nothing is loaded from outside
        start = page.index('<script id="data" type="application/json">') + len('<script id="data" type="application/json">')
        record = json.loads(page[start:page.index("</script>", start)])
        kinds = [it["kind"] for it in record["items"]]
        self.assertEqual(kinds, ["question", "model", "code", "output", "answer"])
        self.assertEqual(record["items"][2]["code"], "# Plot\nprint('plot')")
        self.assertEqual(record["items"][4]["text"], "The chart is saved.")
        result = record["items"][3]["artifacts"]
        self.assertEqual([a["name"] for a in result], ["chart.png", "prefs.json"])
        self.assertIsNotNone(result[0]["file"])
        self.assertIsNone(result[1]["file"])

    def test_the_record_cannot_end_the_script_block_early(self):
        tricky = _conversation(self.root, self.app_data)
        tricky["tasks"][0]["events"][4]["text"] = "</script><b>x</b> & more"
        z = zipfile.ZipFile(BytesIO(audit_export.build(tricky, [self.root])))
        page = z.read("replay.html").decode("utf-8")
        self.assertEqual(page.count("</script>"), 2)  # the data block and the script; nothing from the record


if __name__ == "__main__":
    unittest.main()
