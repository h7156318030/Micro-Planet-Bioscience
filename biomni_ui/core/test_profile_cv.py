import tempfile
import unittest
from pathlib import Path
from unittest import mock

from biomni_ui.core import profile


class KeptCv(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self._tmp.cleanup)
        self.dir = Path(self._tmp.name) / "profile_cv"
        patch = mock.patch.object(profile, "CV_DIR", self.dir)
        patch.start()
        self.addCleanup(patch.stop)

    def test_nothing_is_kept_until_asked(self):
        self.assertIsNone(profile.cv_info())
        self.assertIsNone(profile.cv_file())
        self.assertEqual(profile.cv_block(), "")

    def test_a_kept_cv_has_its_file_its_info_and_its_text_for_the_agent(self):
        info = profile.keep_cv("郝方元-CV.pdf", b"%PDF-1.4 test", "Hao Fangyuan, PhD. Research in gene regulation.", now=100.0)
        self.assertEqual(info["chars"], len("Hao Fangyuan, PhD. Research in gene regulation."))
        self.assertEqual(profile.cv_info()["saved_at"], 100.0)
        self.assertTrue(profile.cv_file().is_file())
        self.assertIn("Research in gene regulation", profile.cv_block())
        self.assertTrue(profile.cv_block().startswith("## About the user"))

    def test_the_info_never_includes_the_text(self):
        profile.keep_cv("cv.txt", b"x", "secret text about the user")
        self.assertNotIn("text", profile.cv_info())

    def test_a_new_cv_replaces_the_old_one(self):
        profile.keep_cv("a.txt", b"a", "first")
        profile.keep_cv("b.txt", b"b", "second")
        self.assertEqual(profile.cv_info()["name"], "b.txt")
        self.assertNotIn("first", profile.cv_block())
        self.assertFalse((self.dir / "a.txt").exists())

    def test_removing_the_cv_deletes_the_file_and_the_text(self):
        profile.keep_cv("cv.txt", b"x", "text")
        profile.remove_cv()
        self.assertIsNone(profile.cv_info())
        self.assertEqual(profile.cv_block(), "")

    def test_a_file_name_cannot_point_outside_the_folder(self):
        profile.keep_cv("../../evil.txt", b"x", "t")
        self.assertEqual(profile.cv_info()["name"], "evil.txt")
        self.assertTrue((self.dir / "evil.txt").is_file())

    def test_the_block_is_capped(self):
        profile.keep_cv("cv.txt", b"x", "y" * (profile.CV_BLOCK_CHARS * 2))
        self.assertLessEqual(len(profile.cv_block()), profile.CV_BLOCK_CHARS + 60)


if __name__ == "__main__":
    unittest.main()
