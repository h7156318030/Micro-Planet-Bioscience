import json
import tempfile
import unittest
import zipfile
from pathlib import Path

from biomni_ui.tools import regression


def run(summary: dict, rows: list[dict]) -> dict:
    return {"summary": summary, "rows": rows}


BASE_SUMMARY = {"finished": 34, "with_errors": 0, "facts_rate": 0.967, "tool_hit_rate": 0.95, "source_rate": 1.0,
                "unsupported_ids_total": 1, "ungrounded_total": 19}
BASE_ROW = {"id": "q01", "category": "db", "status": "done", "facts_ok": 2, "facts_total": 2, "facts_rate": 1.0, "tool_hit": True,
            "source_ok": None, "unsupported_ids": 0}


class Compare(unittest.TestCase):
    def test_the_same_run_has_no_regression(self):
        result = regression.compare(run(BASE_SUMMARY, [BASE_ROW]), run(BASE_SUMMARY, [BASE_ROW]))
        self.assertEqual(result["regressions"], [])
        self.assertIn("no regression", regression.report_text(result))

    def test_a_fall_in_facts_beyond_the_tolerance_is_a_regression(self):
        worse = {**BASE_SUMMARY, "facts_rate": 0.90}
        result = regression.compare(run(BASE_SUMMARY, []), run(worse, []))
        self.assertTrue(any(r.startswith("facts_rate") for r in result["regressions"]))

    def test_a_small_wobble_inside_the_tolerance_is_not(self):
        wobble = {**BASE_SUMMARY, "facts_rate": 0.955, "ungrounded_total": 20}
        self.assertEqual(regression.compare(run(BASE_SUMMARY, []), run(wobble, []))["regressions"], [])

    def test_more_unsupported_identifiers_is_a_regression(self):
        worse = {**BASE_SUMMARY, "unsupported_ids_total": 2}
        self.assertTrue(regression.compare(run(BASE_SUMMARY, []), run(worse, []))["regressions"])

    def test_an_improvement_is_marked_better(self):
        better = {**BASE_SUMMARY, "unsupported_ids_total": 0, "ungrounded_total": 10}
        result = regression.compare(run(BASE_SUMMARY, []), run(better, []))
        self.assertEqual(result["regressions"], [])
        verdicts = {m["metric"]: m["verdict"] for m in result["metrics"]}
        self.assertEqual(verdicts["ungrounded_total"], "better")

    def test_a_question_that_lost_its_tool_is_listed(self):
        lost = {**BASE_ROW, "tool_hit": False, "facts_ok": 1, "facts_rate": 0.5}
        result = regression.compare(run(BASE_SUMMARY, [BASE_ROW]), run(BASE_SUMMARY, [lost]))
        self.assertEqual(result["questions"][0]["id"], "q01")
        self.assertTrue(any("expected tool" in n for n in result["questions"][0]["notes"]))

    def test_a_question_missing_from_the_new_run_is_reported(self):
        result = regression.compare(run(BASE_SUMMARY, [BASE_ROW]), run(BASE_SUMMARY, []))
        self.assertEqual(result["missing_in_after"], ["q01"])


class V4Deliverables(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.dir = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def _docx(self, name: str, body: str) -> None:
        w = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
        paragraphs = "<w:p><w:pPr><w:pStyle w:val=\"Heading1\"/></w:pPr><w:r><w:t>Results</w:t></w:r></w:p>"
        if body:
            paragraphs += f"<w:p><w:r><w:t>{body}</w:t></w:r></w:p>"
        with zipfile.ZipFile(self.dir / name, "w") as z:
            z.writestr("word/document.xml", f'<?xml version="1.0"?><w:document xmlns:w="{w}"><w:body>{paragraphs}</w:body></w:document>')

    def _png(self, name: str) -> None:
        (self.dir / name).write_bytes(b"\x89PNG\r\n\x1a\n" + b"\x00" * 20)

    def test_the_five_tasks_are_defined(self):
        self.assertEqual([t["id"] for t in regression.load_v4()], ["L1", "L2", "L3", "L4", "L5"])

    def test_l3_with_a_headings_only_report_fails(self):
        self._png("km.png")
        self._png("forest.png")
        self._docx("survival_results.docx", "")
        rows = {r["file"]: r for r in regression.check_v4_deliverables(self.dir, "L3")}
        self.assertTrue(rows["Kaplan-Meier plot"]["ok"])
        self.assertFalse(rows["results report with body text"]["ok"])
        self.assertIn("only headings", rows["results report with body text"]["problem"])

    def test_l3_with_everything_passes(self):
        self._png("km.png")
        self._png("forest.png")
        self._docx("survival_results.docx", "治疗组的校正风险比为0.71，95%置信区间0.47至1.06，差异未达到统计学显著性水平。" * 2)
        self.assertTrue(all(r["ok"] for r in regression.check_v4_deliverables(self.dir, "L3")))

    def test_a_missing_deliverable_is_reported(self):
        self._png("km.png")
        rows = {r["file"]: r for r in regression.check_v4_deliverables(self.dir, "L3")}
        self.assertEqual(rows["forest plot"]["problem"], "no such file was produced")

    def test_an_unknown_task_is_an_error(self):
        with self.assertRaises(KeyError):
            regression.check_v4_deliverables(self.dir, "L9")


class Baseline(unittest.TestCase):
    def test_the_saved_baseline_compared_with_itself_shows_no_regression(self):
        path = next(iter(sorted(Path(regression.__file__).resolve().parents[2].glob("ui_data/evalbench/baseline-2026-11-15-*.json"))), None)
        if path is None:
            self.skipTest("the baseline result file is not on this machine")
        data = json.loads(path.read_text(encoding="utf-8"))
        self.assertEqual(regression.compare(data, data)["regressions"], [])


class SavedRuns(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.dir = Path(self._tmp.name)
        (self.dir / "a-run.json").write_text(json.dumps(run(BASE_SUMMARY, [BASE_ROW])), encoding="utf-8")
        (self.dir / "not-a-run.json").write_text("[1, 2]", encoding="utf-8")
        (self.dir / "broken.json").write_text("{", encoding="utf-8")

    def tearDown(self):
        self._tmp.cleanup()

    def test_only_readable_runs_are_summarised(self):
        rows = [regression.run_summary(p) for p in regression.run_files(self.dir)]
        good = [r for r in rows if r]
        self.assertEqual([r["name"] for r in good], ["a-run"])
        self.assertEqual(good[0]["questions"], 1)

    def test_a_run_is_found_by_its_name_only(self):
        self.assertIsNotNone(regression.load_run(self.dir, "a-run"))
        self.assertIsNone(regression.load_run(self.dir, "../a-run"))
        self.assertIsNone(regression.load_run(self.dir, "a-run.json"[:0] + "missing"))
        self.assertIsNone(regression.load_run(self.dir, ".hidden"))
        self.assertIsNone(regression.load_run(self.dir, "not-a-run"))

    def test_a_missing_folder_gives_no_runs(self):
        self.assertEqual(regression.run_files(self.dir / "nowhere"), [])


if __name__ == "__main__":
    unittest.main()
