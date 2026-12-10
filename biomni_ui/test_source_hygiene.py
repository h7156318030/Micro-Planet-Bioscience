"""No control character hides in the sources: a backspace typed where a regular expression's word boundary was meant (`\b`) silently stopped four intent words from matching."""

import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CONTROL = re.compile("[\x00-\x08\x0b\x0e-\x1f]")
SKIP = {".venv", "node_modules", ".next", "__pycache__", "third_party", "ui_data", "workspace"}


class Hygiene(unittest.TestCase):
    def test_no_source_file_holds_a_control_character(self):
        bad = []
        for folder, patterns in (("biomni_ui", ("*.py",)), ("biomni", ("*.py",)), ("web/src", ("*.ts", "*.tsx"))):
            for pattern in patterns:
                for f in (ROOT / folder).rglob(pattern):
                    if SKIP & set(f.relative_to(ROOT).parts):
                        continue
                    try:
                        text = f.read_text(encoding="utf-8")
                    except (OSError, UnicodeDecodeError):
                        continue
                    if CONTROL.search(text):
                        bad.append(str(f.relative_to(ROOT)))
        self.assertEqual(bad, [])

    def test_the_word_intent_pattern_sees_the_file_types_it_names(self):
        from biomni_ui.agent import native_agent as na

        pattern = na.INTENT_TOOLS["word_edit"]
        for text in ("open my budget.xlsx", "edit the report.docx", "the slides.pptx", "update this ppt"):
            self.assertTrue(pattern.search(text), text)
        self.assertTrue(na.UI_WORDS.search("start the app now"))


if __name__ == "__main__":
    unittest.main()
