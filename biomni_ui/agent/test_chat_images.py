import base64
import tempfile
import unittest
from pathlib import Path

from biomni_ui.agent import chat_images

PNG = "data:image/png;base64," + base64.b64encode(b"\x89PNG\r\n\x1a\n" + b"x" * 64).decode()


class SaveAndDescribe(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.folder = Path(self._tmp.name) / "pics"

    def tearDown(self):
        self._tmp.cleanup()

    def test_a_png_is_written_with_its_extension(self):
        path = chat_images.save(PNG, self.folder)
        self.assertEqual(path.suffix, ".png")
        self.assertTrue(path.read_bytes().startswith(b"\x89PNG"))

    def test_only_png_jpeg_and_webp_are_taken(self):
        with self.assertRaisesRegex(ValueError, "PNG, JPEG or WebP"):
            chat_images.save("data:image/svg+xml;base64," + base64.b64encode(b"<svg/>").decode(), self.folder)
        with self.assertRaisesRegex(ValueError, "base64"):
            chat_images.save("data:image/png;base64,@@@not-base64@@@", self.folder)
        with self.assertRaisesRegex(ValueError, "larger than 6 MB"):
            chat_images.save("data:image/png;base64," + base64.b64encode(b"x" * (chat_images.MAX_BYTES + 1)).decode(), self.folder)

    def test_no_picture_model_is_said_plainly(self):
        path = chat_images.save(PNG, self.folder)
        with self.assertRaisesRegex(RuntimeError, "Choose a picture model"):
            chat_images.describe(path, "", None, lambda *a: "never called")

    def test_the_picture_model_is_asked_and_its_answer_is_kept_short(self):
        path = chat_images.save(PNG, self.folder)
        asked = []

        def read(base, key, model, p, question):
            asked.append((base, model, p, question))
            return "A gel with three bands. " + "y" * 3000

        out = chat_images.describe(path, "What is on the gel?", ("https://api.example", "k", "vision-1"), read)
        self.assertEqual(asked[0][:2], ("https://api.example", "vision-1"))
        self.assertEqual(asked[0][3], "What is on the gel?")
        self.assertEqual(len(out), chat_images.MAX_DESCRIPTION)
        self.assertEqual(chat_images.describe(path, "", ("b", "k", "m"), lambda *a: "ok"), "ok")
        self.assertEqual(asked[0][3], "What is on the gel?")

    def test_the_chat_gets_the_words_and_the_description_marked_as_the_picture_models(self):
        self.assertEqual(chat_images.compose("What is this?", "a gel"), "What is this?\n\n[Picture, read by the picture model: a gel]")
        self.assertEqual(chat_images.compose("  ", "a gel"), "[Picture, read by the picture model: a gel]")


if __name__ == "__main__":
    unittest.main()
