"""LibreOffice keeps one profile between conversions; a second conversion at the same time, or a spoiled profile, gets a new one."""

import subprocess
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from biomni_ui import deck_render


class Profile(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        p = mock.patch.object(deck_render, "PROFILE", self.root / "kept_profile")
        p.start()
        self.addCleanup(p.stop)
        self.source = self.root / "a.docx"
        self.source.write_bytes(b"x")
        self.out = self.root / "out"
        self.out.mkdir()
        self.used: list[str] = []
        self.fails_with_kept = False

    def run_soffice(self, cmd, **kw):
        profile = next(x for x in cmd if x.startswith("-env:UserInstallation=")).split("=", 1)[1]
        self.used.append(profile)
        if self.fails_with_kept and profile.endswith("/kept_profile"):
            return SimpleNamespace(returncode=1)
        (Path(cmd[cmd.index("--outdir") + 1]) / "a.pdf").write_bytes(b"%PDF")
        return SimpleNamespace(returncode=0)

    def convert(self):
        with mock.patch.object(subprocess, "run", self.run_soffice):
            return deck_render.convert("soffice", self.source, "pdf", str(self.out), 5)

    def test_the_same_profile_serves_one_conversion_after_another(self):
        self.assertEqual(self.convert(), self.out / "a.pdf")
        self.convert()
        self.assertEqual(len(set(self.used)), 1)
        self.assertTrue(self.used[0].startswith("file:") and self.used[0].endswith("/kept_profile"))

    def test_while_it_is_held_another_conversion_uses_a_new_one(self):
        with deck_render._kept_profile() as first, deck_render._kept_profile() as second:
            self.assertEqual((first, second), (self.root / "kept_profile", None))
            self.convert()
        self.assertFalse(self.used[-1].endswith("/kept_profile"))
        self.convert()  # let go again
        self.assertTrue(self.used[-1].endswith("/kept_profile"))

    def test_a_spoiled_profile_is_thrown_away_after_a_new_one_works(self):
        (self.root / "kept_profile").mkdir()
        self.fails_with_kept = True
        self.assertIsNotNone(self.convert())
        self.assertEqual(len(self.used), 2)
        self.assertFalse((self.root / "kept_profile").exists())


if __name__ == "__main__":
    unittest.main()
