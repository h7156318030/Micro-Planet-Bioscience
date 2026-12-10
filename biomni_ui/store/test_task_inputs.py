import tempfile
import unittest
from pathlib import Path

from biomni_ui.store import task_inputs


class TaskInputs(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self._tmp.cleanup)
        self.folder = Path(self._tmp.name)

    def test_what_was_picked_is_kept_and_read_back(self):
        given = [{"kind": "file", "id": "data/expression.csv"}, {"kind": "project_file", "id": "notes.md"}]
        task_inputs.record(self.folder, "t1", given)
        self.assertEqual(task_inputs.read(self.folder, "t1"), given)

    def test_skills_and_tools_are_not_inputs_and_duplicates_collapse(self):
        given = [{"kind": "skill", "id": "figure-style"}, {"kind": "tool", "id": "pubmed"}, {"kind": "file", "id": "a.csv"}, {"kind": "file", "id": "a.csv"}]
        self.assertEqual(task_inputs.clean(given), [{"kind": "file", "id": "a.csv"}])

    def test_no_input_writes_nothing(self):
        self.assertEqual(task_inputs.record(self.folder, "t2", [{"kind": "skill", "id": "x"}]), [])
        self.assertFalse((self.folder / "execution_trace").exists())
        self.assertEqual(task_inputs.read(self.folder, "t2"), [])

    def test_task_id_cannot_leave_its_folder(self):
        task_inputs.record(self.folder, "../../escape", [{"kind": "file", "id": "a.csv"}])
        self.assertFalse((self.folder.parent / "escape.json").exists())
        self.assertEqual(task_inputs.read(self.folder, "../../escape"), [{"kind": "file", "id": "a.csv"}])

    def test_a_damaged_file_reads_as_no_inputs(self):
        path = self.folder / "execution_trace" / "inputs" / "t3.json"
        path.parent.mkdir(parents=True)
        path.write_text("{not json", encoding="utf-8")
        self.assertEqual(task_inputs.read(self.folder, "t3"), [])


if __name__ == "__main__":
    unittest.main()
