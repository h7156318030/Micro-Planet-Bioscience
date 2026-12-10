"""Rendering a deck to pictures and looking at a picture with the account model. The model is stubbed; LibreOffice is used
for real when it is installed (it is skipped otherwise)."""

import base64
import json
import os
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from biomni_ui import deck_render
from biomni_ui.agent import fast_tools
from biomni_ui.models import vision_chatgpt
from biomni_ui.agent import native_agent


class Render(unittest.TestCase):
    def test_a_missing_file_or_a_non_deck_is_refused_in_words(self):
        self.assertIn("error", json.loads(deck_render.render_deck("nope.pptx")))
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
            p = Path(d, "x.docx")
            p.write_bytes(b"x")
            self.assertIn("error", json.loads(deck_render.render_deck(str(p))))

    def test_without_libreoffice_the_reply_says_the_layout_was_not_checked(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
            p = Path(d, "deck.pptx")
            p.write_bytes(b"x")
            with mock.patch.object(deck_render, "find_soffice", return_value=None):
                msg = json.loads(deck_render.render_deck(str(p)))["error"]
        self.assertIn("not checked", msg)

    def test_real_render_writes_one_picture_per_page(self):
        soffice = deck_render.find_soffice()
        if soffice is None:
            self.skipTest("LibreOffice is not installed")
        sample = Path("ppt_old_tool_test.pptx")
        if not sample.is_file():
            self.skipTest("sample deck not present")
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
            deck = Path(d, "check.pptx")
            shutil.copy(sample, deck)
            out = json.loads(deck_render.render_deck(str(deck)))
            self.assertGreaterEqual(out["count"], 1)
            for page in out["pages"]:
                self.assertEqual(Path(page).read_bytes()[:8], b"\x89PNG\r\n\x1a\n")


class AccountLook(unittest.TestCase):
    def test_the_picture_is_sent_as_an_image_part_and_the_answer_returned(self):
        from PIL import Image

        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
            webp = Path(d, "p.webp")
            Image.new("RGB", (20, 20), (1, 2, 3)).save(webp, format="WEBP")
            reply = [{"type": "message", "content": [{"type": "output_text", "text": "Text is cut off at the right edge."}]}]
            with mock.patch.object(native_agent, "call_model", return_value=(reply, {"seconds": 1})) as call:
                answer = vision_chatgpt.describe(webp, "Is anything wrong?", "gpt-6-luna")
        self.assertEqual(answer, "Text is cut off at the right edge.")
        items = call.call_args.args[3]
        parts = items[0]["content"]
        self.assertEqual(parts[0]["text"], "Is anything wrong?")
        self.assertTrue(parts[1]["image_url"].startswith("data:image/png;base64,"))
        raw = base64.b64decode(parts[1]["image_url"].split(",", 1)[1])
        self.assertEqual(raw[:8], b"\x89PNG\r\n\x1a\n")

    def test_a_non_picture_is_refused(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
            p = Path(d, "x.txt")
            p.write_text("hi", encoding="utf-8")
            with self.assertRaises(RuntimeError):
                vision_chatgpt.describe(p, "?", "gpt-6-luna")


class Registry(unittest.TestCase):
    def test_render_deck_is_registered(self):
        self.assertIn("render_deck", {s["name"] for s in fast_tools.SCHEMAS})


if __name__ == "__main__":
    unittest.main()
