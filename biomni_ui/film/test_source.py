"""The session frozen into records for a film."""

import json
import unittest

from biomni_ui.film import source
from biomni_ui.film.testing import CONVERSATION


class Frozen(unittest.TestCase):
    def test_the_session_becomes_ordered_records_with_the_text_of_the_session(self):
        f = source.freeze(CONVERSATION)
        self.assertEqual([r["kind"] for r in f["records"]], ["request", "operation", "operation", "file", "answer"])
        self.assertEqual([r["position"] for r in f["records"]], [1, 2, 3, 4, 5])  # strictly increasing
        op = f["records"][1]
        self.assertEqual((op["title"], op["output"], op["elapsed"]), ("Load the three cohorts", "(1204, 18)", 0.4))
        self.assertIn("df = load('a')", op["code"])  # the code is the code, not a description of it
        self.assertEqual(f["omitted"], 4)  # status, plan, reasoning, done: bookkeeping, left out
        self.assertEqual(f["language"], "en")
        self.assertEqual([x["name"] for x in f["files"]], ["fit.png"])
        self.assertTrue(f["files"][0]["image"])

    def test_a_chinese_session_is_marked_chinese(self):
        c = json.loads(json.dumps(CONVERSATION))
        c["tasks"][0]["prompt"] = "比较分位数归一化和中位数归一化在三个队列上的表现。"
        c["tasks"][0]["events"][7]["text"] = "分位数归一化拟合更好，在三个队列上都保持稳定。"
        self.assertEqual(source.freeze(c)["language"], "zh")

    def test_long_text_is_cut_and_marked_not_summarised(self):
        c = json.loads(json.dumps(CONVERSATION))
        c["tasks"][0]["events"][3]["code"] = "x = 1\n" * 1000
        f = source.freeze(c)
        op = next(r for r in f["records"] if r["kind"] == "operation")
        self.assertTrue(op["cut"])
        self.assertLessEqual(len(op["code"]), source.MAX_CODE + 1)
        self.assertTrue(op["code"].endswith("…"))

    def test_the_same_file_is_listed_once(self):
        c = json.loads(json.dumps(CONVERSATION))
        c["tasks"][0]["events"][4]["artifacts"] = [{"name": "fit.png", "path": "ws/fit.png"}]
        self.assertEqual(len(source.freeze(c)["files"]), 1)


if __name__ == "__main__":
    unittest.main()
