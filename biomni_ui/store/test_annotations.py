"""Comments on result files (biomni_ui/annotations.py): a comment on a figure keeps the code that drew it, and the agent reads that code
with the comment. The comments are kept in a temporary folder, so no conversation is touched."""

import tempfile
import unittest
from pathlib import Path

from biomni_ui.store import annotations


class AnnotationsWithCode(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self._tmp.cleanup)
        self.conv = Path(self._tmp.name)

    def test_the_code_that_wrote_the_file_is_kept_with_the_comment(self):
        code = [{"title": "plot the bars", "language": "python", "code": "ax.bar(x, y)"}]
        a = annotations.add(self.conv, "/results/fig.png", "make drug B a different colour", quote="spot x=73.6% y=31.5%", code=code)
        stored = annotations.list_items(self.conv)[0]
        self.assertEqual(stored["id"], a["id"])
        self.assertEqual(stored["code"], [{"title": "plot the bars", "language": "python", "code": "ax.bar(x, y)"}])

    def test_only_the_first_blocks_and_a_bounded_amount_of_code_are_kept(self):
        code = [{"title": f"step {i}", "language": "python", "code": "x" * 5000} for i in range(5)]
        a = annotations.add(self.conv, "fig.png", "note", code=code)
        self.assertEqual(len(a["code"]), annotations.MAX_CODE_BLOCKS)
        self.assertEqual(len(a["code"][0]["code"]), annotations.MAX_CODE_CHARS)

    def test_a_comment_without_code_has_an_empty_list(self):
        a = annotations.add(self.conv, "fig.png", "no code known")
        self.assertEqual(a["code"], [])

    def test_the_prompt_text_carries_the_code_under_its_comment(self):
        code = [{"title": "plot the bars", "language": "python", "code": "ax.bar(x, y)\nax.set_title('t')"}]
        items = [annotations.add(self.conv, "fig.png", "make drug B a different colour", code=code)]
        text = annotations.as_prompt_text(items)
        self.assertIn("- fig.png: make drug B a different colour", text)
        self.assertIn("Code that wrote fig.png (plot the bars):", text)
        self.assertIn("  ax.bar(x, y)", text)
        self.assertIn("  ax.set_title('t')", text)

    def test_an_older_comment_without_the_field_still_reads(self):
        text = annotations.as_prompt_text([{"path": "fig.png", "text": "old comment", "quote": ""}])
        self.assertIn("- fig.png: old comment", text)
        self.assertNotIn("Code that wrote", text)


if __name__ == "__main__":
    unittest.main()
